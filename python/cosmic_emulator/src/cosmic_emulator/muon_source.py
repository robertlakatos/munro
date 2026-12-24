"""Muon event generation (``docs/physics_models.md`` sections 2.4 and 2.5).

Exact rejection sampling of the joint density of zenith angle and energy through a horizontal plane,

    p(θ, E) ∝ dI/(dE dΩ)(E, θ) cos θ sin θ,   0 ≤ θ ≤ θ_max,  E_lo ≤ E ≤ E_max,

with the proposal of section 2.4: θ from the density ∝ cosⁿθ sin θ by the proven inverse CDF (n = 3),
then ln E from a piecewise-constant envelope of h(θ, u) = dI/(dE dΩ)(e^u, θ) e^u cos θ / cosⁿθ on the
zenith bin of θ. A pair is accepted with probability h(θ, u) G_j / (env_jk G_max), where env_jk is the
envelope on cell k of bin j and G_j its integral over u. This is the algorithm of section 2.4 with
the energy integral J(θ) evaluated by the same rejection step instead of a table: steps 2-4 there are
θ ~ cosⁿθ sin θ, accept with w(θ)/w_max, then E | θ; here (θ, E) are accepted jointly, which samples
the same density exactly without interpolating J(θ). The envelope takes the largest value of h at the
corners and midpoints of each cell, times ``ENVELOPE_SAFETY``; a sample above it raises an error.

E_lo is max(``muon_energy_min_gev``, m_μc²), because E is the total energy (QUESTIONS.md Q18, Q29).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np
import numpy.typing as npt

from cosmic_emulator.models import muon

FloatArray = npt.NDArray[np.float64]

#: Exponent n of the zenith proposal (section 2.4: n = 3, cos²θ intensity times cos θ).
PROPOSAL_EXPONENT: Final = 3
ZENITH_BINS: Final = 96
ENERGY_CELLS: Final = 192
#: Points per cell edge at which h is evaluated to build the envelope (corners and interior points).
ENVELOPE_POINTS: Final = 5
ENVELOPE_SAFETY: Final = 1.05
#: Quadrature of the plane rate (as the converged Lean vector, section 2.1).
RATE_THETA_INTERVALS: Final = 1024
RATE_ENERGY_INTERVALS: Final = 4096
#: Proposals drawn per batch, as a multiple of the muons still needed.
BATCH_FACTOR: Final = 4
MIN_BATCH: Final = 64


class EnvelopeError(RuntimeError):
    """A sampled point lies above the rejection envelope (the sampler would be biased)."""


@dataclass(frozen=True)
class SampledMuons:
    """Directions and energies of generated muons (map frame)."""

    theta_rad: FloatArray
    phi_rad: FloatArray
    energy_gev: FloatArray
    positive: npt.NDArray[np.bool_]

    @property
    def travel_direction(self) -> FloatArray:
        """Unit vectors of travel (downward), spec section 3 direction convention."""
        sin_theta = np.sin(self.theta_rad)
        arrival = np.stack(
            [sin_theta * np.cos(self.phi_rad), sin_theta * np.sin(self.phi_rad), np.cos(self.theta_rad)], axis=1
        )
        result: FloatArray = -arrival
        return result

    @property
    def kinetic_energy_mev(self) -> FloatArray:
        """Kinetic energy T = E − m_μc² in MeV."""
        result: FloatArray = self.energy_gev * muon.MEV_PER_GEV - muon.MUON_MASS_MEV
        return result


class MuonSource:
    """Sampler of (θ, φ, E, charge) for muons crossing a horizontal plane."""

    def __init__(self, theta_max_rad: float, energy_min_gev: float, energy_max_gev: float) -> None:
        """Precompute the rate per unit area and the rejection envelope.

        Raises:
            ValueError: if the angular or energy range is empty.
        """
        # QUESTION(Q29): the flux is in total energy, so energies below the muon mass are excluded.
        energy_lo_gev = max(energy_min_gev, muon.MUON_MASS_MEV / muon.MEV_PER_GEV)
        if not (0.0 < theta_max_rad < math.pi / 2) or not (energy_lo_gev < energy_max_gev):
            raise ValueError(
                f"empty muon range: theta_max {theta_max_rad} rad, energy {energy_lo_gev}..{energy_max_gev} GeV"
            )
        self.theta_max_rad = theta_max_rad
        self.energy_lo_gev = energy_lo_gev
        self.energy_max_gev = energy_max_gev
        self.rate_m2_s = muon.plane_rate_m2_s(
            theta_max_rad, energy_lo_gev, energy_max_gev, RATE_THETA_INTERVALS, RATE_ENERGY_INTERVALS
        )
        self.theta_edges = np.linspace(0.0, theta_max_rad, ZENITH_BINS + 1)
        self.u_edges = np.linspace(math.log(energy_lo_gev), math.log(energy_max_gev), ENERGY_CELLS + 1)
        self.envelope = self._envelope()
        du = np.diff(self.u_edges)
        self.bin_integral = self.envelope @ du
        self.max_integral = float(np.max(self.bin_integral))
        self.cell_cdf = np.cumsum(self.envelope * du, axis=1) / self.bin_integral[:, np.newaxis]
        self.cell_cdf[:, -1] = 1.0

    def _h(self, theta: FloatArray, u: FloatArray) -> FloatArray:
        cos_theta = np.cos(theta)
        result: FloatArray = (
            muon.flux_m2_s_sr_gev(np.exp(u), cos_theta) * np.exp(u) / np.power(cos_theta, PROPOSAL_EXPONENT - 1)
        )
        return result

    def _envelope(self) -> FloatArray:
        fractions = np.linspace(0.0, 1.0, ENVELOPE_POINTS)
        theta = (self.theta_edges[:-1, np.newaxis] + np.diff(self.theta_edges)[:, np.newaxis] * fractions).ravel()
        u = (self.u_edges[:-1, np.newaxis] + np.diff(self.u_edges)[:, np.newaxis] * fractions).ravel()
        values = self._h(theta[:, np.newaxis], u[np.newaxis, :])
        values = values.reshape(ZENITH_BINS, ENVELOPE_POINTS, ENERGY_CELLS, ENVELOPE_POINTS)
        result: FloatArray = values.max(axis=(1, 3)) * ENVELOPE_SAFETY
        return result

    @property
    def efficiency(self) -> float:
        """Expected acceptance probability of one proposal (mean bin integral over the maximum)."""
        weights = np.diff(muon.zenith_cdf(PROPOSAL_EXPONENT, self.theta_max_rad, self.theta_edges))
        return float(np.sum(weights * self.bin_integral) / self.max_integral) / ENVELOPE_SAFETY

    def sample(self, count: int, rng: np.random.Generator) -> SampledMuons:
        """Draw ``count`` muons; every random number comes from ``rng`` in a fixed order.

        Raises:
            EnvelopeError: if a proposal lies above the envelope.
        """
        thetas: list[FloatArray] = []
        energies: list[FloatArray] = []
        accepted = 0
        while accepted < count:
            batch = max(MIN_BATCH, BATCH_FACTOR * (count - accepted))
            uniforms = rng.random((batch, 4))
            theta = np.asarray(muon.zenith_inverse_cdf(PROPOSAL_EXPONENT, self.theta_max_rad, uniforms[:, 0]))
            theta = np.minimum(theta, self.theta_max_rad)
            j = np.minimum(np.searchsorted(self.theta_edges, theta, side="right") - 1, ZENITH_BINS - 1)
            k = np.minimum(np.sum(self.cell_cdf[j] <= uniforms[:, 1:2], axis=1), ENERGY_CELLS - 1)
            u = self.u_edges[k] + uniforms[:, 2] * (self.u_edges[k + 1] - self.u_edges[k])
            h = self._h(theta, u)
            envelope = self.envelope[j, k]
            if np.any(h > envelope):
                raise EnvelopeError(f"muon proposal above the envelope at theta {theta[h > envelope][0]} rad")
            keep = uniforms[:, 3] * envelope * self.max_integral < h * self.bin_integral[j]
            thetas.append(theta[keep])
            energies.append(np.exp(u[keep]))
            accepted += int(np.sum(keep))
        theta_all = np.concatenate(thetas)[:count]
        energy_all = np.concatenate(energies)[:count]
        phi = rng.random(count) * 2.0 * math.pi
        positive = rng.random(count) < muon.positive_fraction()
        return SampledMuons(theta_all, phi, energy_all, positive)
