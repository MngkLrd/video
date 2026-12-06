.pragma library

var dark = {
    window: "#0b0d10",
    panel: "#12161c",
    surface: "#171d25",
    raised: "#1d2530",
    hover: "#252e3a",
    field: "#10151c",
    button: "#1a2029",
    border: "#293342",
    borderStrong: "#39485a",
    text: "#e9eef6",
    muted: "#9aa8b8",
    disabledText: "#687789",
    disabledSurface: "#1c222b",
    accent: "#83b6ff",
    accentHover: "#a8cbff",
    accentPressed: "#6397e6",
    accentText: "#0b1728",
    selected: "#243b57",
    selectedText: "#ddebff",
    warning: "#e7b77b",
    error: "#f18b8b"
}

var light = {
    window: "#e9edf3",
    panel: "#ffffff",
    surface: "#edf1f7",
    raised: "#e8edf4",
    hover: "#dee6f2",
    field: "#e8edf4",
    button: "#edf1f7",
    border: "#c6cfdd",
    borderStrong: "#aebbd0",
    text: "#202a39",
    muted: "#627088",
    disabledText: "#8793a6",
    disabledSurface: "#e8edf4",
    accent: "#2864af",
    accentHover: "#2359a0",
    accentPressed: "#1b4e92",
    accentText: "#ffffff",
    selected: "#dce8fa",
    selectedText: "#225da8",
    warning: "#87500c",
    error: "#b42318"
}

function color(name, lightTheme) {
    var palette = lightTheme ? light : dark
    return palette[name] !== undefined ? palette[name] : palette.text
}
