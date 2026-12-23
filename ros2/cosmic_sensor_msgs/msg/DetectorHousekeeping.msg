# Detector status, published at 1 Hz.

string INTERFACE_VERSION = "0.1.0"

std_msgs/Header header
string interface_version          # interface version of the publisher, e.g. "0.1.0"
float32 temperature_c
float32 pressure_pa
float32 relative_humidity         # 0..1
float32 absolute_humidity_g_m3
float32 sipm_bias_v
float32 time_acceleration         # 1.0 on real hardware
float32 muon_rate_hz              # raw coincidence rate over the last second
float32 neutron_rate_hz           # raw pulse rate over the last second
