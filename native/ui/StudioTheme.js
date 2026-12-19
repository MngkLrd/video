.pragma library

// Mint controls, teal audio and warm edit markers on neutral surfaces.
var dark = {
    window: "#101215",
    panel: "#171a1e",
    surface: "#14171a",
    raised: "#202429",
    hover: "#2a3036",
    field: "#0e1114",
    button: "#24292f",
    border: "#2c3136",
    borderStrong: "#495158",
    text: "#f3f5f6",
    muted: "#9ea8b1",
    disabledText: "#838c95",
    disabledSurface: "#1b2024",
    accent: "#70ecc1",
    accentHover: "#92f8d4",
    accentPressed: "#42cfa4",
    accentText: "#08251f",
    selected: "#1b3631",
    selectedText: "#a0f4da",
    success: "#64d9b3",
    warning: "#ffd166",
    error: "#ff7486",
    videoTrack: "#566cc1",
    audioTrack: "#47cbb6",
    audioAlt: "#55d9c2",
    effectsTrack: "#ff9d42",
    subtitleTrack: "#ffe04b",
    censorTrack: "#ff4e5e",
    markerTrack: "#4fe0d1",
    meterSafe: "#b65cff",
    meterWarn: "#ffd34e",
    meterHot: "#ff4d5e"
}

var light = {
    window: "#f5f7f8",
    panel: "#ffffff",
    surface: "#ffffff",
    raised: "#e9edf2",
    hover: "#dfe4eb",
    field: "#f7f8fa",
    button: "#f0f2f5",
    border: "#d1d6de",
    borderStrong: "#aeb6c2",
    text: "#1a1d23",
    muted: "#596672",
    disabledText: "#929aa5",
    disabledSurface: "#e7eaef",
    accent: "#007457",
    accentHover: "#00694e",
    accentPressed: "#00533f",
    accentText: "#ffffff",
    selected: "#d9f4e9",
    selectedText: "#075943",
    success: "#16835f",
    warning: "#9b6800",
    error: "#c12e42",
    videoTrack: "#455976",
    audioTrack: "#13796c",
    audioAlt: "#168878",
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
