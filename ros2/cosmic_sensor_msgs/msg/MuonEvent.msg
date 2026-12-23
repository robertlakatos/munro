# One coincidence in the muon tracker.
# header.frame_id is "<capsule_id>/muon_detector_link" ("muon_detector_link" for an empty capsule_id); header.stamp is the simulation time (or wall-clock time
# on real hardware) of the step that produced the event.

std_msgs/Header header
uint64 event_id               # unique per detector run, increasing
int64 exposure_time_ns        # physical exposure clock; runs time_acceleration times faster than sim time
MuonHit[] hits                # all fired bars in the coincidence window
