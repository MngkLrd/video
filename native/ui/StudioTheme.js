.pragma library

// Premium monochrome workspace. Saturated colors are reserved for media data.
var dark = {
    window: "#08090b",
    panel: "#101216",
    surface: "#15181d",
    raised: "#1c2026",
    hover: "#262b33",
    field: "#0d0f12",
    button: "#191d22",
    border: "#292e36",
    borderStrong: "#3c434d",
    text: "#f1f3f6",
    muted: "#969da7",
    disabledText: "#626a75",
    disabledSurface: "#171a1f",
    accent: "#eceff3",
    accentHover: "#ffffff",
    accentPressed: "#c5cbd3",
    accentText: "#090a0c",
    selected: "#2b3038",
    selectedText: "#ffffff",
    success: "#7ce6bd",
    warning: "#ffd166",
    error: "#ff6472",
    videoTrack: "#7e8998",
    audioTrack: "#bd55ff",
    audioAlt: "#ff4fa3",
    effectsTrack: "#ff9d42",
    subtitleTrack: "#ffe04b",
    censorTrack: "#ff4e5e",
    markerTrack: "#4fe0d1",
    meterSafe: "#b65cff",
    meterWarn: "#ffd34e",
    meterHot: "#ff4d5e"
}

var light = {
    window: "#e8ebef",
    panel: "#ffffff",
    surface: "#f3f5f8",
    raised: "#e9edf2",
    hover: "#dfe4eb",
    field: "#f7f8fa",
    button: "#f0f2f5",
    border: "#d1d6de",
    borderStrong: "#aeb6c2",
    text: "#1a1d23",
    muted: "#68717e",
    disabledText: "#929aa5",
    disabledSurface: "#e7eaef",
    accent: "#22262d",
    accentHover: "#08090b",
    accentPressed: "#454c57",
    accentText: "#ffffff",
    selected: "#dce1e8",
    selectedText: "#171a20",
    success: "#16835f",
    warning: "#9b6800",
    error: "#c12e42",
    videoTrack: "#7e8998",
    audioTrack: "#a33bd8",
    audioAlt: "#d93683",
    effectsTrack: "#d87920",
    subtitleTrack: "#b28a00",
    censorTrack: "#d93648",
    markerTrack: "#138f86",
    meterSafe: "#a33bd8",
    meterWarn: "#b28a00",
    meterHot: "#d93648"
}

function color(name, lightTheme) {
    var palette = lightTheme ? light : dark
    return palette[name] !== undefined ? palette[name] : palette.text
}

function trackColor(kind, index, lightTheme) {
    if (kind === "video") return color("videoTrack", lightTheme)
    if (kind === "effects") return color("effectsTrack", lightTheme)
    if (kind === "censor") return color("censorTrack", lightTheme)
    if (kind === "subtitle") return color("subtitleTrack", lightTheme)
    if (kind === "marker") return color("markerTrack", lightTheme)
    return color((Number(index || 0) % 2) ? "audioAlt" : "audioTrack", lightTheme)
}

function trackWash(kind, index, lightTheme) {
    var c = trackColor(kind, index, lightTheme)
    return lightTheme ? c : c
}

function meterColor(level, lightTheme) {
    if (level >= 0.98) return color("meterHot", lightTheme)
    if (level >= 0.72) return color("meterWarn", lightTheme)
    return color("meterSafe", lightTheme)
}
