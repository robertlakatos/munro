# Detector status, published at 1 Hz on /<capsule_id>/cosmic/housekeeping.
# header.frame_id is "<capsule_id>/detector_mount" ("detector_mount" for an empty capsule_id).

string INTERFACE_VERSION = "0.3.0"

std_msgs/Header header
string interface_version          # interface version of the publisher, e.g. "0.3.0"
string capsule_id                 # "c01".."c99", or "" for the single-pod case (added in 0.2.0)
float32 temperature_c
float32 pressure_pa
float32 relative_humidity         # 0..1
float32 absolute_humidity_g_m3
float32 sipm_bias_v
float32 time_acceleration         # 1.0 on real hardware
float32 muon_rate_hz              # raw coincidence rate over the last second
float32 neutron_rate_hz           # raw pulse rate over the last second
