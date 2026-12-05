package main

import (
	"bufio"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"time"
	"unicode/utf16"
	"unsafe"

	webview2 "github.com/jchv/go-webview2"
	"github.com/jchv/go-webview2/webviewloader"
	"golang.org/x/sys/windows"
)

const appTitle = "Twitch AI Clipper"
const noWindow = 0x08000000

var (
	user32         = windows.NewLazySystemDLL("user32.dll")
	commonControls = windows.NewLazySystemDLL("comctl32.dll")
	dialogs        = windows.NewLazySystemDLL("comdlg32.dll")
	dwm            = windows.NewLazySystemDLL("dwmapi.dll")
	shell32        = windows.NewLazySystemDLL("shell32.dll")
	ole32          = windows.NewLazySystemDLL("ole32.dll")
	messageBox     = user32.NewProc("MessageBoxW")
	showWindow     = user32.NewProc("ShowWindow")
	findWindow     = user32.NewProc("FindWindowW")
	setForeground  = user32.NewProc("SetForegroundWindow")
	isIconic       = user32.NewProc("IsIconic")

	setWindowSubclass = commonControls.NewProc("SetWindowSubclass")
	defSubclassProc   = commonControls.NewProc("DefSubclassProc")
	getOpenFileName   = dialogs.NewProc("GetOpenFileNameW")
	dlgError          = dialogs.NewProc("CommDlgExtendedError")
)

func alert(message string, flags uintptr) uintptr {
	title, _ := windows.UTF16PtrFromString(appTitle)
	body, _ := windows.UTF16PtrFromString(message)
	result, _, _ := messageBox.Call(0, uintptr(unsafe.Pointer(body)), uintptr(unsafe.Pointer(title)), flags)
	runtime.KeepAlive(body)
	runtime.KeepAlive(title)
	return result
}

func main() {
	runtime.LockOSThread()
	if err := run(); err != nil {
		log.Print(err)
		alert(err.Error(), 0x10)
	}
}

func run() error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	root := filepath.Dir(exe)
	digest := sha256.Sum256([]byte(strings.ToLower(root)))
	mutexName, _ := windows.UTF16PtrFromString(fmt.Sprintf("Local\\TwitchAIClipper-%x", digest[:12]))
	mutex, _, mutexError := windows.NewLazySystemDLL("kernel32.dll").NewProc("CreateMutexW").Call(0, 0, uintptr(unsafe.Pointer(mutexName)))
	runtime.KeepAlive(mutexName)
	if mutex == 0 {
		return fmt.Errorf("Не удалось создать окно запуска: %w", mutexError)
	}
	defer windows.CloseHandle(windows.Handle(mutex))
	if errors.Is(mutexError, windows.ERROR_ALREADY_EXISTS) {
		class, _ := windows.UTF16PtrFromString("webview")
		caption, _ := windows.UTF16PtrFromString(windowTitle())
		existing, _, _ := findWindow.Call(uintptr(unsafe.Pointer(class)), uintptr(unsafe.Pointer(caption)))
		runtime.KeepAlive(class)
		runtime.KeepAlive(caption)
		if existing != 0 {
			minimized, _, _ := isIconic.Call(existing)
			if minimized != 0 {
				showWindow.Call(existing, 9)
			}
			setForeground.Call(existing)
		}
		return nil
	}

	dataDir := filepath.Join(root, "AppPayload", "user_data")
	if err := os.MkdirAll(dataDir, 0700); err != nil {
		return fmt.Errorf("Распакуй архив в папку, куда можно записывать файлы. %w", err)
	}
	logPath := filepath.Join(dataDir, "desktop.log")
	logFile, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		return fmt.Errorf("Не удалось открыть журнал запуска: %w", err)
	}
	defer logFile.Close()
	log.SetOutput(logFile)
	defer log.SetOutput(io.Discard)
	log.Printf("%s 0.41.3", appTitle)

	if err := checkWebView(root); err != nil {
		return err
	}
	engine, address, err := startEngine(root, dataDir)
	if err != nil {
		return fmt.Errorf("Не удалось запустить движок. Распакуй архив целиком.\n\n%v\n\nЖурнал: %s", err, logPath)
	}
	defer engine.stop()
	dark := startupTheme(dataDir) != "light"
	background := "FF171A20"
	if !dark {
		background = "FFE9EDF3"
	}
	if err := os.Setenv("WEBVIEW2_DEFAULT_BACKGROUND_COLOR", background); err != nil {
		log.Printf("Цвет фона окна: %v", err)
	}
	view := webview2.NewWithOptions(webview2.WebViewOptions{
		DataPath:  filepath.Join(dataDir, "WebView2"),
		AutoFocus: true,
		WindowOptions: webview2.WindowOptions{
			Title: windowTitle(), Width: 1380, Height: 880, IconId: 1,
		},
	})
	if view == nil {
		return fmt.Errorf("Не удалось открыть WebView2. Журнал: %s", logPath)
	}
	hwnd := uintptr(view.Window())
	view.SetSize(760, 500, webview2.HintMin)
	setWindowAppearance(hwnd, dark)
	if err := bindWindowCommands(view, hwnd, address); err != nil {
		return fmt.Errorf("Не удалось подключить команды приложения: %w", err)
	}
	installDPIHandler(hwnd)
	if len(os.Args) > 1 {
		file, err := filepath.Abs(os.Args[1])
		if err == nil {
			value, _ := json.Marshal(file)
			view.Init("document.addEventListener('DOMContentLoaded',()=>{" + localScript(address, "window.clipperDesktop?.importFile("+string(value)+")") + "})")
		}
	}
	view.Navigate(address + "/?desktop=1")
	showWindow.Call(hwnd, 3) // SW_MAXIMIZE
	go func() {
		<-engine.finished
		view.Dispatch(func() {
			alert("Движок завершился. Проверь журнал desktop.log в папке AppPayload\\user_data.", 0x10)
			view.Destroy()
		})
	}()
	view.Run()
	return nil
}

func windowTitle() string { return appTitle + " 0.41.3" }

func checkWebView(root string) error {
	version, err := webviewloader.GetInstalledVersion()
	if err == nil && version != "" {
		log.Printf("WebView2 %s", version)
		return nil
	}
	installer := filepath.Join(root, "runtime", "MicrosoftEdgeWebview2Setup.exe")
	if _, err := os.Stat(installer); err != nil {
		return errors.New("Для запуска нужен Microsoft Edge WebView2 Runtime. Установи его с сайта Microsoft и открой приложение снова.")
	}
	if alert("Для запуска нужен Microsoft Edge WebView2 Runtime. Установить его сейчас? Понадобится интернет.", 0x24) != 6 {
		return errors.New("Без WebView2 приложение не может открыть рабочее окно.")
	}
	cmd := exec.Command(installer, "/silent", "/install")
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("Установка WebView2 завершилась с ошибкой: %w", err)
	}
	if version, err = webviewloader.GetInstalledVersion(); err != nil || version == "" {
		return errors.New("Windows пока не видит WebView2 Runtime. Проверь установку и открой приложение снова.")
	}
	return nil
}

type engineProcess struct {
	input    io.WriteCloser
	finished chan struct{}
	cmd      *exec.Cmd
}

func startEngine(root, dataDir string) (*engineProcess, string, error) {
	python := filepath.Join(root, "runtime", "python.exe")
	app := filepath.Join(root, "AppPayload")
	media := filepath.Join(root, "runtime", "ffmpeg")
	browserCache := filepath.Join(dataDir, "ms-playwright")
	if _, err := os.Stat(browserCache); os.IsNotExist(err) {
		legacy := filepath.Join(root, "runtime", "ms-playwright")
		if info, err := os.Stat(legacy); err == nil && info.IsDir() {
			browserCache = legacy
		}
	}

	cmd := exec.Command(python, "-X", "utf8", "-u", filepath.Join(app, "desktop_backend.py"), dataDir)
	cmd.Dir = app
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: noWindow}
	cmd.Env = append(os.Environ(), "PATH="+media+";"+os.Getenv("PATH"),
		"PLAYWRIGHT_BROWSERS_PATH="+browserCache, "CLIPPER_DESKTOP=1")
	if path := filepath.Join(root, "runtime", "site-packages", "certifi", "cacert.pem"); fileExists(path) {
		cmd.Env = append(cmd.Env, "SSL_CERT_FILE="+path)
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return nil, "", err
	}
	cmd.Stderr = cmd.Stdout
	input, err := cmd.StdinPipe()
	if err != nil {
		return nil, "", err
	}
	if err = cmd.Start(); err != nil {
		return nil, "", err
	}
	engine := &engineProcess{input: input, finished: make(chan struct{}), cmd: cmd}
	ready := make(chan string, 1)
	go func() {
		defer close(engine.finished)
		scanner := bufio.NewScanner(stdout)
		scanner.Buffer(make([]byte, 4096), 1024*1024)
		for scanner.Scan() {
			line := scanner.Text()
			if address, ok := strings.CutPrefix(line, "CLIPPER_READY "); ok {
				select {
				case ready <- address:
				default:
				}
			} else {
				log.Print(line)
			}
		}
		if err := scanner.Err(); err != nil {
			log.Printf("Журнал движка: %v", err)
			_, _ = io.Copy(io.Discard, stdout)
		}
		if err := cmd.Wait(); err != nil {
			log.Printf("Движок: %v", err)
		}
	}()

	select {
	case address := <-ready:
		client := &http.Client{Timeout: 250 * time.Millisecond}
		if parsed, parseError := url.Parse(address); parseError == nil && parsed.Scheme == "http" && parsed.Hostname() == "127.0.0.1" && parsed.Port() != "" {
			for i := 0; i < 30; i++ {
				response, err := client.Get(address + "/api/state")
				if err == nil {
					response.Body.Close()
					if response.StatusCode == http.StatusOK {
						return engine, address, nil
					}
				}
				time.Sleep(100 * time.Millisecond)
			}
		}
	case <-engine.finished:
	case <-time.After(20 * time.Second):
	}
	engine.stop()
	return nil, "", errors.New("Локальный движок не ответил при запуске.")
}

func (engine *engineProcess) stop() {
	_ = engine.input.Close()
	select {
	case <-engine.finished:
	case <-time.After(12 * time.Second):
		_ = engine.cmd.Process.Kill()
	}
}

func fileExists(path string) bool {
	info, err := os.Stat(path)
	return err == nil && !info.IsDir()
}

func localScript(origin, script string) string {
	return "if(window===window.top&&location.origin===" + strconv.Quote(origin) + "){" + script + "}"
}

func startupTheme(dataDir string) string {
	file, err := os.Open(filepath.Join(dataDir, "settings.json"))
	if err != nil {
		return ""
	}
	defer file.Close()
	var settings struct {
		Theme string `json:"theme"`
	}
	if err := json.NewDecoder(io.LimitReader(file, 64*1024)).Decode(&settings); err != nil {
		return ""
	}
	return settings.Theme
}

func setWindowAppearance(hwnd uintptr, useDark bool) {
	dark := int32(0)
	if useDark {
		dark = 1
	}
	dwm.NewProc("DwmSetWindowAttribute").Call(hwnd, 20, uintptr(unsafe.Pointer(&dark)), unsafe.Sizeof(dark))
}

func importFromDialog(view webview2.WebView, hwnd uintptr, origin string) {
	path, err := chooseVideo(hwnd)
	if err != nil {
		alert(err.Error(), 0x10)
	} else if path != "" {
		value, _ := json.Marshal(path)
		view.Eval(localScript(origin, "window.clipperDesktop?.importFile("+string(value)+")"))
	}
}

// Explorer copies file paths as CF_HDROP. Read only after an explicit paste request.
// Do not read clipboard text, images or any other format here.
func clipboardFilePaths(owner uintptr) []string {
	open := user32.NewProc("OpenClipboard")
	closeClipboard := user32.NewProc("CloseClipboard")
	get := user32.NewProc("GetClipboardData")
	query := shell32.NewProc("DragQueryFileW")
	ok, _, _ := open.Call(owner)
	if ok == 0 {
		return nil
	}
	defer closeClipboard.Call()
	handle, _, _ := get.Call(15) // CF_HDROP
	if handle == 0 {
		return nil
	}
	count, _, _ := query.Call(handle, 0xffffffff, 0, 0)
	if count > 50 {
		count = 50
	}
	paths := make([]string, 0, count)
	for i := uintptr(0); i < count; i++ {
		n, _, _ := query.Call(handle, i, 0, 0)
		if n == 0 || n > 32767 {
			continue
		}
		buf := make([]uint16, n+1)
		read, _, _ := query.Call(handle, i, uintptr(unsafe.Pointer(&buf[0])), n+1)
		if read == 0 || read > n {
			continue
		}
		path := windows.UTF16ToString(buf)
		if info, err := os.Stat(path); err == nil && info.Mode().IsRegular() {
			paths = append(paths, path)
		}
	}
	return paths
}

func bindWindowCommands(view webview2.WebView, hwnd uintptr, origin string) error {
	var nonce [32]byte
	if _, err := rand.Read(nonce[:]); err != nil {
		return err
	}
	token := fmt.Sprintf("%x", nonce)
	if err := view.Bind("clipperWindowCommand", func(key, action, argument string) error {
		if subtle.ConstantTimeCompare([]byte(key), []byte(token)) != 1 {
			return errors.New("Команда окна недоступна.")
		}
		switch action {
		case "open":
			view.Dispatch(func() { importFromDialog(view, hwnd, origin) })
		case "paste-files":
			view.Dispatch(func() {
				paths := clipboardFilePaths(hwnd)
				if paths == nil {
					paths = []string{}
				}
				value, _ := json.Marshal(paths)
				view.Eval(localScript(origin, "window.clipperPasteMediaPaths?.("+string(value)+")"))
			})
		case "folder":
			view.Dispatch(func() {
				path := chooseFolder(hwnd)
				if path != "" {
					value, _ := json.Marshal(path)
					view.Eval(localScript(origin, "const f=document.getElementById('productionFolder');if(f){f.value="+string(value)+";f.dispatchEvent(new Event('input',{bubbles:true}))}"))
				}
			})
		case "theme":
			if argument != "light" && argument != "dark" {
				return errors.New("Неизвестная тема.")
			}
			setWindowAppearance(hwnd, argument == "dark")
		default:
			return errors.New("Неизвестная команда окна.")
		}
		return nil
	}); err != nil {
		return err
	}
	key := strconv.Quote(token)
	view.Init(localScript(origin, "window.clipperNative=Object.freeze({openFile:()=>clipperWindowCommand("+key+
		",'open',''),pasteFiles:()=>clipperWindowCommand("+key+",'paste-files',''),openFolder:()=>clipperWindowCommand("+key+",'folder',''),theme:name=>clipperWindowCommand("+key+",'theme',name)})"))
	return nil
}

// Keep Windows title-bar controls and DPI resizing. All product commands are
// exposed in the application toolbar, which follows the selected colour theme.
func installDPIHandler(hwnd uintptr) {
	callback := windows.NewCallback(func(window, message, wParam, lParam, id, context uintptr) uintptr {
		if message == 0x02E0 && lParam != 0 { // WM_DPICHANGED
			// LPARAM is a native RECT pointer. Copy instead of casting an integer
			// to a Go pointer; the default handler still runs if the copy fails.
			var rect struct{ left, top, right, bottom int32 }
			read := windows.NewLazySystemDLL("kernel32.dll").NewProc("ReadProcessMemory")
			ok, _, _ := read.Call(uintptr(windows.CurrentProcess()), lParam, uintptr(unsafe.Pointer(&rect)), unsafe.Sizeof(rect), 0)
			if ok != 0 {
				user32.NewProc("SetWindowPos").Call(window, 0, uintptr(rect.left), uintptr(rect.top),
					uintptr(rect.right-rect.left), uintptr(rect.bottom-rect.top), 0x14)
			}
		}
		res, _, _ := defSubclassProc.Call(window, message, wParam, lParam)
		return res
	})
	setWindowSubclass.Call(hwnd, callback, 1, 0)
}

type openFileName struct {
	size                   uint32
	owner, instance        uintptr
	filter, customFilter   *uint16
	maxCustom, filterIndex uint32
	file                   *uint16
	maxFile                uint32
	fileTitle              *uint16
	maxTitle               uint32
	initialDir, title      *uint16
	flags                  uint32
	fileOffset, fileExt    uint16
	defaultExt             *uint16
	customData, hook       uintptr
	templateName           *uint16
	reserved               uintptr
	dwReserved, flagsEx    uint32
}

func chooseVideo(owner uintptr) (string, error) {
	file := make([]uint16, 32768)
	filter := utf16.Encode([]rune("Медиафайлы\x00*.mp4;*.mkv;*.mov;*.webm;*.avi;*.m4v;*.ts;*.flv;*.wav;*.mp3;*.m4a;*.flac;*.ogg;*.opus;*.png;*.jpg;*.jpeg;*.webp;*.bmp\x00Все файлы\x00*.*\x00\x00"))
	title, _ := windows.UTF16PtrFromString("Открыть видео")
	dialog := openFileName{
		owner: owner, filter: &filter[0], filterIndex: 1, file: &file[0], maxFile: uint32(len(file)),
		title: title, flags: 0x00080000 | 0x00001000 | 0x00000800 | 0x00000008,
	}
	dialog.size = uint32(unsafe.Sizeof(dialog))
	result, _, _ := getOpenFileName.Call(uintptr(unsafe.Pointer(&dialog)))
	runtime.KeepAlive(dialog)
	if result == 0 {
		if code, _, _ := dlgError.Call(); code != 0 {
			return "", fmt.Errorf("Не удалось открыть окно выбора файла (0x%x).", code)
		}
		return "", nil
	}
	return windows.UTF16ToString(file), nil
}

type browseInfo struct {
	owner, root        uintptr
	displayName, title *uint16
	flags              uint32
	callback, data     uintptr
	image              int32
}

func chooseFolder(owner uintptr) string {
	title, _ := windows.UTF16PtrFromString("Выберите папку с видеозаписями")
	display := make([]uint16, 260)
	info := browseInfo{owner: owner, displayName: &display[0], title: title, flags: 0x00000001 | 0x00000040}
	pidl, _, _ := shell32.NewProc("SHBrowseForFolderW").Call(uintptr(unsafe.Pointer(&info)))
	runtime.KeepAlive(info)
	if pidl == 0 {
		return ""
	}
	defer ole32.NewProc("CoTaskMemFree").Call(pidl)
	path := make([]uint16, 260)
	ok, _, _ := shell32.NewProc("SHGetPathFromIDListW").Call(pidl, uintptr(unsafe.Pointer(&path[0])))
	if ok == 0 {
		return ""
	}
	return windows.UTF16ToString(path)
}
