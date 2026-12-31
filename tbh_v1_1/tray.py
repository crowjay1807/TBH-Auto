"""Windows notification icon. Tk dispatches the native messages on its UI thread."""
from pathlib import Path
import win32api
import win32con as wc
import win32gui as gui

ICON = Path(__file__).resolve().parent.parent / "templates" / "tbh.ico"


class Tray:
    def __init__(self, root, quit_app):
        self.root = root
        self.quit = quit_app
        self.pending = None
        self.shown = False
        self.icon = self.hwnd = None
        self.event = wc.WM_APP + 20
        self.restart = gui.RegisterWindowMessage("TaskbarCreated")
        self.cls = gui.WNDCLASS()
        self.cls.hInstance = win32api.GetModuleHandle(None)
        self.cls.lpszClassName = f"TBHAutoTray{id(self)}"
        self.cls.lpfnWndProc = self._message
        gui.RegisterClass(self.cls)
        try:
            self.hwnd = gui.CreateWindow(self.cls.lpszClassName, "", 0, 0, 0, 0, 0,
                                         0, 0, self.cls.hInstance, None)
            self.icon = gui.LoadImage(0, str(ICON), wc.IMAGE_ICON, 0, 0, wc.LR_LOADFROMFILE)
        except Exception:
            self.close()
            raise

    def _message(self, hwnd, msg, wp, lp):
        if msg == self.restart and self.shown:
            self.shown = False
            self.pending = self.restore
        elif msg == self.event and lp == wc.WM_LBUTTONUP:
            self.pending = self.restore
        elif msg == self.event and lp == wc.WM_RBUTTONUP:
            self.pending = self._menu
        else:
            return gui.DefWindowProc(hwnd, msg, wp, lp)
        return 0

    def dispatch(self):
        # Never enter Tcl from a native window procedure.
        action, self.pending = self.pending, None
        if action:
            action()

    def _menu(self):
        hwnd = self.hwnd
        menu = gui.CreatePopupMenu()
        try:
            gui.AppendMenu(menu, wc.MF_STRING, 1, "Mở TBH Auto")
            gui.AppendMenu(menu, wc.MF_STRING, 2, "Thoát")
            x, y = gui.GetCursorPos()
            gui.SetForegroundWindow(hwnd)
            choice = gui.TrackPopupMenu(menu, wc.TPM_RETURNCMD | wc.TPM_RIGHTBUTTON,
                                        x, y, 0, hwnd, None)
            gui.PostMessage(hwnd, wc.WM_NULL, 0, 0)
            if choice:
                self.pending = self.restore if choice == 1 else self.quit
        finally:
            gui.DestroyMenu(menu)

    def hide(self):
        if not self.shown:
            flags = gui.NIF_ICON | gui.NIF_MESSAGE | gui.NIF_TIP
            gui.Shell_NotifyIcon(gui.NIM_ADD, (self.hwnd, 1, flags, self.event,
                                              self.icon, "TBH Auto • Nhấn để mở"))
            self.shown = True
        self.root.withdraw()

    def _remove(self):
        if self.shown:
            self.shown = False
            try:
                gui.Shell_NotifyIcon(gui.NIM_DELETE, (self.hwnd, 1))
            except gui.error:
                pass

    def restore(self):
        self.root.deiconify()
        self.root.lift()
        self._remove()

    def close(self):
        self._remove()
        if self.hwnd:
            gui.DestroyWindow(self.hwnd)
        if self.icon:
            gui.DestroyIcon(self.icon)
        gui.UnregisterClass(self.cls.lpszClassName, self.cls.hInstance)
