# One coincidence in the muon tracker.
# header.frame_id is "muon_detector_link"; header.stamp is the simulation time (or wall-clock time
# on real hardware) of the step that produced the event.

std_msgs/Header header
uint64 event_id               # unique per detector run, increasing
int64 exposure_time_ns        # physical exposure clock; runs time_acceleration times faster than sim time
MuonHit[] hits                # all fired bars in the coincidence window
