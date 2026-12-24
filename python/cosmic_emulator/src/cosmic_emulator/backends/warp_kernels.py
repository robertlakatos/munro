"""Warp kernels of the fast backend (T09); no ROS or Isaac Sim imports, so T11 can share them.

Every kernel computes in float64 with the same formulas and the same operation order as the numpy
reference, so ray hits and bar crossings agree with it to the last bits:

* :func:`trace_rays`: the ray-triangle test of :func:`cosmic_emulator.geometry.triangle_hits`
  (Möller and Trumbore 1997), on a bounding-volume hierarchy over the reference's triangle chunks. The
  hierarchy is stored in depth-first order with a *miss* link per node, so traversal needs no stack
  (Smits 1998, "Efficiency issues for ray tracing"). The box test is
  :func:`cosmic_emulator.geometry.box_exit`; a ray is tested against a chunk's triangles exactly when
  the reference tests it, because a node's box contains its chunks' boxes and the slab test is
  monotone under rounding.
* :func:`bar_chords`: :func:`cosmic_emulator.detector.box_chords` and the path length and middle of
  :func:`cosmic_emulator.detector.bar_path_lengths`.
* :func:`sample_proposals`: one proposal of :meth:`cosmic_emulator.muon_source.MuonSource.sample`
  (zenith by the proven inverse CDF, energy cell from the envelope CDF, joint acceptance) with the flux
  of :func:`cosmic_emulator.models.muon.flux_m2_s_sr_gev`, plus azimuth and charge.
* :func:`fire_bars`: the hit model of :func:`cosmic_emulator.detector.fire` per (muon, bar).

The last two draw random numbers from Warp's counter-based generator (``wp.rand_init(seed, index)``):
the results do not depend on the device's thread order, and a seed drawn from the host stream makes
them reproducible. Uniforms in [0, 1) are built from two 32-bit draws with 53 bits, as numpy does.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Final

import warp as wp

from cosmic_emulator.models import muon
from cosmic_emulator.muon_source import PROPOSAL_EXPONENT

if TYPE_CHECKING:
    Vec3dArray = Any
    Float64Array = Any
    Int32Array = Any
    Int64Array = Any
    Float64Array2D = Any
    Int32Array2D = Any
    Int64Array2D = Any
else:
    Vec3dArray = wp.array(dtype=wp.vec3d)
    Float64Array = wp.array(dtype=wp.float64)
    Int32Array = wp.array(dtype=wp.int32)
    Int64Array = wp.array(dtype=wp.int64)
    Float64Array2D = wp.array2d(dtype=wp.float64)
    Int32Array2D = wp.array2d(dtype=wp.int32)
    Int64Array2D = wp.array2d(dtype=wp.int64)

#: Marker of a leaf-less (inner) node in the hierarchy.
INNER_NODE: Final = -1
#: 2^26 and 2^53: a 53-bit uniform is (a·2^26 + b)/2^53 with a, b of 27 and 26 bits.
TWO_POW_26: Final = 67108864
TWO_POW_53: Final = 9007199254740992.0
SHIFT_27_BITS: Final = 5
SHIFT_26_BITS: Final = 6

_GUAN_P1 = wp.constant(wp.float64(muon.GUAN_P1))
_GUAN_P2 = wp.constant(wp.float64(muon.GUAN_P2))
_GUAN_P3 = wp.constant(wp.float64(muon.GUAN_P3))
_GUAN_P4 = wp.constant(wp.float64(muon.GUAN_P4))
_GUAN_P5 = wp.constant(wp.float64(muon.GUAN_P5))
_FLUX_SCALE = wp.constant(wp.float64(muon.CM2_PER_M2 * muon.FLUX_NORM_CM2_S_SR_GEV))
_SPECTRAL_INDEX = wp.constant(wp.float64(muon.SPECTRAL_INDEX))
_LOW_ENERGY_GEV = wp.constant(wp.float64(muon.LOW_ENERGY_GEV))
_LOW_ENERGY_EXPONENT = wp.constant(wp.float64(muon.LOW_ENERGY_EXPONENT))
_MESON_FACTOR = wp.constant(wp.float64(muon.MESON_FACTOR))
_PION_ENERGY_GEV = wp.constant(wp.float64(muon.PION_ENERGY_GEV))
_KAON_ENERGY_GEV = wp.constant(wp.float64(muon.KAON_ENERGY_GEV))
_KAON_WEIGHT = wp.constant(wp.float64(muon.KAON_WEIGHT))
_PROPOSAL_EXPONENT = wp.constant(wp.float64(PROPOSAL_EXPONENT))
_TWO_POW_26 = wp.constant(wp.uint64(TWO_POW_26))
_TWO_POW_53 = wp.constant(wp.float64(TWO_POW_53))
_TWO_PI = wp.constant(wp.float64(2.0 * math.pi))


# --- geometry ------------------------------------------------------------------------------------------
@wp.func
def slab_low(o: wp.float64, d: wp.float64, low: wp.float64, high: wp.float64, inf: wp.float64) -> wp.float64:
    """Entry parameter of a line into one slab (``np.minimum(t1, t2)``, parallel lines by containment)."""
    if d == wp.float64(0.0):
        if o >= low and o <= high:
            return -inf
        return inf
    inverse = wp.float64(1.0) / d
    return wp.min((low - o) * inverse, (high - o) * inverse)


@wp.func
def slab_high(o: wp.float64, d: wp.float64, low: wp.float64, high: wp.float64, inf: wp.float64) -> wp.float64:
    """Exit parameter of a line out of one slab (``np.maximum(t1, t2)``)."""
    if d == wp.float64(0.0):
        if o >= low and o <= high:
            return inf
        return -inf
    inverse = wp.float64(1.0) / d
    return wp.max((low - o) * inverse, (high - o) * inverse)


@wp.func
def ray_enters_box(o: wp.vec3d, d: wp.vec3d, low: wp.vec3d, high: wp.vec3d, inf: wp.float64) -> bool:
    """Whether a ray (t ≥ 0) meets a box: the finite case of :func:`geometry.box_exit`."""
    t_enter = wp.max(
        wp.max(slab_low(o[0], d[0], low[0], high[0], inf), slab_low(o[1], d[1], low[1], high[1], inf)),
        slab_low(o[2], d[2], low[2], high[2], inf),
    )
    t_enter = wp.max(t_enter, wp.float64(0.0))
    t_exit = wp.min(
        wp.min(slab_high(o[0], d[0], low[0], high[0], inf), slab_high(o[1], d[1], low[1], high[1], inf)),
        slab_high(o[2], d[2], low[2], high[2], inf),
    )
    return t_exit >= t_enter


@wp.kernel
def trace_rays(
    origins: Vec3dArray,
    directions: Vec3dArray,
    node_low: Vec3dArray,
    node_high: Vec3dArray,
    node_chunk: Int32Array,
    node_miss: Int32Array,
    chunk_start: Int32Array,
    chunk_count: Int32Array,
    v0: Vec3dArray,
    v1: Vec3dArray,
    v2: Vec3dArray,
    parallel_epsilon: wp.float64,
    inf: wp.float64,
    capacity: wp.int32,
    counts: Int32Array,
    hit_t: Float64Array2D,
    hit_cos: Float64Array2D,
    hit_triangle: Int32Array2D,
):
    """All hits (t > 0) of one ray with the scene's triangles; ``counts`` may exceed ``capacity``."""
    i = wp.tid()
    o = origins[i]
    d = directions[i]
    found = wp.int32(0)
    node = wp.int32(0)
    nodes = node_chunk.shape[0]
    while node < nodes:
        if not ray_enters_box(o, d, node_low[node], node_high[node], inf):
            node = node_miss[node]
            continue
        chunk = node_chunk[node]
        if chunk == INNER_NODE:
            node = node + 1
            continue
        start = chunk_start[chunk]
        for triangle in range(start, start + chunk_count[chunk]):
            a = v0[triangle]
            edge1 = v1[triangle] - a
            edge2 = v2[triangle] - a
            pvec = wp.cross(d, edge2)
            det = wp.dot(edge1, pvec)
            if wp.abs(det) <= parallel_epsilon:
                continue
            inv_det = wp.float64(1.0) / det
            tvec = o - a
            u = wp.dot(tvec, pvec) * inv_det
            qvec = wp.cross(tvec, edge1)
            v = wp.dot(d, qvec) * inv_det
            t = wp.dot(edge2, qvec) * inv_det
            if u >= wp.float64(0.0) and v >= wp.float64(0.0) and u + v <= wp.float64(1.0) and t > wp.float64(0.0):
                if found < capacity:
                    normal = wp.cross(edge1, edge2)
                    normal = normal / wp.length(normal)
                    hit_t[i, found] = t
                    hit_cos[i, found] = wp.abs(wp.dot(d, normal))
                    hit_triangle[i, found] = triangle
                found = found + 1
        node = node_miss[node]
    counts[i] = found


@wp.kernel
def bar_chords(
    origins: Vec3dArray,
    directions: Vec3dArray,
    low: Vec3dArray,
    high: Vec3dArray,
    inf: wp.float64,
    length: Float64Array2D,
    middle: Float64Array2D,
):
    """Path length and middle parameter of one line in one bar (0 where it misses)."""
    i, bar = wp.tid()
    o = origins[i]
    d = directions[i]
    lo = low[bar]
    hi = high[bar]
    t_in = wp.max(
        wp.max(slab_low(o[0], d[0], lo[0], hi[0], inf), slab_low(o[1], d[1], lo[1], hi[1], inf)),
        slab_low(o[2], d[2], lo[2], hi[2], inf),
    )
    t_out = wp.min(
        wp.min(slab_high(o[0], d[0], lo[0], hi[0], inf), slab_high(o[1], d[1], lo[1], hi[1], inf)),
        slab_high(o[2], d[2], lo[2], hi[2], inf),
    )
    if t_out > t_in:
        length[i, bar] = t_out - t_in
        middle[i, bar] = wp.float64(0.5) * (t_in + t_out)
    else:
        length[i, bar] = wp.float64(0.0)
        middle[i, bar] = wp.float64(0.0)


# --- random numbers ---------------------------------------------------------------------------------------
@wp.func
def uniform53(first: wp.uint32, second: wp.uint32) -> wp.float64:
    """A uniform in [0, 1) with 53 random bits from two 32-bit draws.

    The caller draws ``wp.randu(state)`` twice itself: a ``wp.func`` gets the generator state by value,
    so drawing inside it would not advance the caller's state.
    """
    a = wp.uint64(first >> wp.uint32(SHIFT_27_BITS))
    b = wp.uint64(second >> wp.uint32(SHIFT_26_BITS))
    return wp.float64(a * _TWO_POW_26 + b) / _TWO_POW_53


# --- muon source --------------------------------------------------------------------------------------------
@wp.func
def flux_m2_s_sr_gev(energy_gev: wp.float64, cos_theta: wp.float64) -> wp.float64:
    """Guan et al. (2015), Eq. 2 and 3, as :func:`cosmic_emulator.models.muon.flux_m2_s_sr_gev`."""
    numerator = (
        cos_theta * cos_theta
        + _GUAN_P1 * _GUAN_P1
        + _GUAN_P2 * wp.pow(cos_theta, _GUAN_P3)
        + _GUAN_P4 * wp.pow(cos_theta, _GUAN_P5)
    )
    denominator = wp.float64(1.0) + _GUAN_P1 * _GUAN_P1 + _GUAN_P2 + _GUAN_P4
    cs = wp.sqrt(numerator / denominator)
    base = energy_gev * (wp.float64(1.0) + _LOW_ENERGY_GEV / (energy_gev * wp.pow(cs, _LOW_ENERGY_EXPONENT)))
    meson = wp.float64(1.0) / (wp.float64(1.0) + _MESON_FACTOR * energy_gev * cs / _PION_ENERGY_GEV) + _KAON_WEIGHT / (
        wp.float64(1.0) + _MESON_FACTOR * energy_gev * cs / _KAON_ENERGY_GEV
    )
    return _FLUX_SCALE * wp.pow(base, -_SPECTRAL_INDEX) * meson


@wp.func
def proposal_weight(theta: wp.float64, u: wp.float64) -> wp.float64:
    """h(θ, u) of :meth:`MuonSource._h`: flux × e^u / cos^(n−1) θ."""
    cos_theta = wp.cos(theta)
    energy = wp.exp(u)
    return flux_m2_s_sr_gev(energy, cos_theta) * energy / wp.pow(cos_theta, _PROPOSAL_EXPONENT - wp.float64(1.0))


@wp.func
def upper_bound(values: Float64Array, start: wp.int32, count: wp.int32, x: wp.float64) -> wp.int32:
    """Number of entries ≤ x in the sorted range ``values[start:start+count]``."""
    lo = wp.int32(0)
    hi = count
    while lo < hi:
        mid = (lo + hi) // 2
        if values[start + mid] <= x:
            lo = mid + 1
        else:
            hi = mid
    return lo


@wp.kernel
def sample_proposals(
    seed: wp.int32,
    offset: wp.int32,
    theta_max: wp.float64,
    zenith_norm: wp.float64,
    theta_edges: Float64Array,
    u_edges: Float64Array,
    cell_cdf: Float64Array,
    envelope: Float64Array,
    bin_integral: Float64Array,
    max_integral: wp.float64,
    positive_fraction: wp.float64,
    theta_out: Float64Array,
    u_out: Float64Array,
    phi_out: Float64Array,
    positive_out: Int32Array,
    keep_out: Int32Array,
    above_out: Int32Array,
):
    """One proposal (θ, ln E) with its acceptance decision, azimuth and charge."""
    i = wp.tid()
    state = wp.rand_init(seed, offset + i)
    bins = bin_integral.shape[0]
    cells = u_edges.shape[0] - 1
    u0 = uniform53(wp.randu(state), wp.randu(state))
    u1 = uniform53(wp.randu(state), wp.randu(state))
    u2 = uniform53(wp.randu(state), wp.randu(state))
    u3 = uniform53(wp.randu(state), wp.randu(state))
    theta = wp.acos(
        wp.pow(wp.float64(1.0) - u0 * zenith_norm, wp.float64(1.0) / (_PROPOSAL_EXPONENT + wp.float64(1.0)))
    )
    theta = wp.min(theta, theta_max)
    j = wp.min(upper_bound(theta_edges, 0, bins + 1, theta) - 1, bins - 1)
    k = wp.min(upper_bound(cell_cdf, j * cells, cells, u1), cells - 1)
    u = u_edges[k] + u2 * (u_edges[k + 1] - u_edges[k])
    h = proposal_weight(theta, u)
    env = envelope[j * cells + k]
    above_out[i] = wp.where(h > env, 1, 0)
    keep_out[i] = wp.where(u3 * env * max_integral < h * bin_integral[j], 1, 0)
    theta_out[i] = theta
    u_out[i] = u
    phi_out[i] = uniform53(wp.randu(state), wp.randu(state)) * _TWO_PI
    positive_out[i] = wp.where(uniform53(wp.randu(state), wp.randu(state)) < positive_fraction, 1, 0)


# --- hits ---------------------------------------------------------------------------------------------------
@wp.kernel
def fire_bars(
    seed: wp.int32,
    length_m: Float64Array2D,
    t_mid_m: Float64Array2D,
    speed_m_s: Float64Array,
    light_yield_pe_per_m: wp.float64,
    time_jitter_ps: wp.float64,
    ps_per_s: wp.float64,
    amplitude_pe: Int64Array2D,
    time_ps: Int64Array2D,
):
    """Poisson photoelectrons and the jittered time of one muon in one bar (0 where not crossed)."""
    i, bar = wp.tid()
    bars = length_m.shape[1]
    state = wp.rand_init(seed, i * bars + bar)
    length = length_m[i, bar]
    if length <= wp.float64(0.0):
        amplitude_pe[i, bar] = wp.int64(0)
        time_ps[i, bar] = wp.int64(0)
        return
    amplitude_pe[i, bar] = wp.int64(wp.poisson(state, wp.float32(light_yield_pe_per_m * length)))
    jitter = wp.float64(wp.randn(state)) * time_jitter_ps
    time_ps[i, bar] = wp.int64(wp.rint(t_mid_m[i, bar] / speed_m_s[i] * ps_per_s + jitter))
