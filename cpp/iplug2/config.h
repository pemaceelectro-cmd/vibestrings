// VibeStrings plug-in configuration (read by iPlug2 and by the resource compiler).
#define PLUG_NAME "VibeStrings"
#define PLUG_MFR "VibeOrgan"
#define PLUG_VERSION_HEX 0x00000100
#define PLUG_VERSION_STR "0.1.0"
#define PLUG_UNIQUE_ID 'VbSt'
#define PLUG_MFR_ID 'VbOr'
#define PLUG_URL_STR "https://github.com/pemaceelectro-cmd/vibestrings"
#define PLUG_EMAIL_STR ""
#define PLUG_COPYRIGHT_STR "Copyright 2026 VibeOrgan"
#define PLUG_CLASS_NAME VibeStrings

#define BUNDLE_NAME "VibeStrings"
#define BUNDLE_MFR "VibeOrgan"
#define BUNDLE_DOMAIN "com"

#define SHARED_RESOURCES_SUBPATH "VibeStrings"

#define PLUG_CHANNEL_IO "0-2"

#define PLUG_LATENCY 0
#define PLUG_TYPE 1
#define PLUG_DOES_MIDI_IN 1
#define PLUG_DOES_MIDI_OUT 0
#define PLUG_DOES_MPE 0
#define PLUG_DOES_STATE_CHUNKS 1
#define PLUG_HAS_UI 1
#define PLUG_WIDTH 880
#define PLUG_HEIGHT 400
#define PLUG_FPS 60
#define PLUG_SHARED_RESOURCES 0
#define PLUG_HOST_RESIZE 0
// The controls open their menu themselves (Controls.cpp): that of IGraphics stays closed in the VST3 hosts that have none of their own.
#define IGRAPHICS_NO_CONTEXT_MENU

#define AUV2_ENTRY VibeStrings_Entry
#define AUV2_ENTRY_STR "VibeStrings_Entry"
#define AUV2_FACTORY VibeStrings_Factory
#define AUV2_VIEW_CLASS VibeStrings_View
#define AUV2_VIEW_CLASS_STR "VibeStrings_View"

#define AAX_TYPE_IDS 'VSI1', 'VSI2'
#define AAX_PLUG_MFR_STR "VibeOrgan"
#define AAX_PLUG_NAME_STR "VibeStrings\nVBST"
#define AAX_DOES_AUDIOSUITE 0
#define AAX_PLUG_CATEGORY_STR "Synth"

#define VST3_SUBCATEGORY "Instrument|Synth"

#define CLAP_MANUAL_URL "https://github.com/pemaceelectro-cmd/vibestrings/blob/main/docs/PLUGIN.md"
#define CLAP_SUPPORT_URL "https://github.com/pemaceelectro-cmd/vibestrings/issues"
#define CLAP_DESCRIPTION "Strings computed from their physics: guitars, basses, bowed strings, piano, harpsichord"
#define CLAP_FEATURES "instrument", "synthesizer", "stereo"

#define APP_NUM_CHANNELS 2
#define APP_N_VECTOR_WAIT 0
#define APP_MULT 1
#define APP_COPY_AUV3 0
#define APP_SIGNAL_VECTOR_SIZE 64

#define ROBOTO_FN "Roboto-Regular.ttf"
#define ROBOTO_BOLD_FN "Roboto-Bold.ttf"
