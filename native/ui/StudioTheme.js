.pragma library

// Indigo controls, teal audio and warm edit markers on neutral surfaces.
var dark = {
    window: "#0d0e13",
    panel: "#17181f",
    surface: "#14151b",
    raised: "#20212b",
    hover: "#2b2d3b",
    field: "#101117",
    button: "#22242e",
    border: "#2b2d37",
    borderStrong: "#4b4e60",
    text: "#eef0f7",
    muted: "#a2a6b8",
    disabledText: "#7d8194",
    disabledSurface: "#1d1e26",
    accent: "#ad9dff",
    accentHover: "#c5baff",
    accentPressed: "#9584e8",
    accentText: "#16102f",
    selected: "#312b4c",
    selectedText: "#d0c8ff",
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
    accent: "#5942c8",
    accentHover: "#4832b8",
    accentPressed: "#412e98",
    accentText: "#ffffff",
    selected: "#ede9ff",
    selectedText: "#4630a3",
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
