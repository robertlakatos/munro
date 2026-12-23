# Simulation-only ground truth for one generated muon. Never used by onboard software.
# Published on /<capsule_id>/cosmic/sim/truth/muon; header.frame_id is "map";
# vectors and points are in the map frame (ENU).

std_msgs/Header header
uint64 event_id                    # matches MuonEvent.event_id when the muon was detected
geometry_msgs/Vector3 direction    # unit vector of travel
float32 energy_gev                 # kinetic energy at the top of the scene
geometry_msgs/Point entry_point    # crossing point with the top tracker plane
float32 opacity_kg_m2              # sum of density x path length above the detector
bool reached_detector              # false if absorbed in the scene
string[] material_ids              # materials crossed, in order
float32[] path_lengths_m           # path length in each material, same order as material_ids
