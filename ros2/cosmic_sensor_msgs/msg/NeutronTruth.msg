# Simulation-only ground truth for the neutron module, published at 1 Hz.

std_msgs/Header header
float32 expected_rate_hz           # expected pulse rate before Poisson sampling
float32 footprint_soil_moisture    # footprint-weighted volumetric water content, m3/m3
float32 footprint_radius_m         # radius holding 86 % of the signal
