# One fired scintillator bar of the muon tracker.
# Channel numbering (spec section 4): channel_id = 26 * plane + 13 * layer + bar.

uint8 NUM_PLANES = 3
uint8 NUM_LAYERS_PER_PLANE = 2
uint8 NUM_BARS_PER_LAYER = 13
uint16 NUM_CHANNELS = 78
uint8 LAYER_MEASURES_X = 0    # bars run along Y, SiPM at the +Y end
uint8 LAYER_MEASURES_Y = 1    # bars run along X, SiPM at the +X end

uint16 channel_id             # 0..77
uint8 plane                   # 0..2, bottom to top
uint8 layer                   # LAYER_MEASURES_X or LAYER_MEASURES_Y
uint8 bar                     # 0..12, increasing along the measured axis
float32 amplitude_pe          # signal amplitude in photoelectrons
int32 time_offset_ps          # hit time relative to the event time, picoseconds
