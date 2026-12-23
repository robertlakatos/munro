# One pulse from a neutron sensor layer. Neutron/gamma separation is done downstream using psd_value.
# header.frame_id is "<capsule_id>/neutron_detector_link" ("neutron_detector_link" for an empty capsule_id).

uint8 CHANNEL_LOWER = 0
uint8 CHANNEL_UPPER = 1

std_msgs/Header header
uint64 pulse_id               # unique per detector run, increasing
int64 exposure_time_ns        # physical exposure clock, see MuonEvent
uint8 channel_id              # CHANNEL_LOWER or CHANNEL_UPPER
float32 amplitude_pe          # pulse amplitude in photoelectrons
float32 psd_value             # pulse-shape discrimination value, dimensionless
