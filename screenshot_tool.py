import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import os
import time
import threading
from datetime import datetime
import pyautogui
from PIL import ImageGrab
import json

# Try to import optional dependencies for global hotkeys and window management
try:
    import keyboard
except ImportError:
    keyboard = None

try:
    import pygetwindow as gw
except ImportError:
    gw = None

# Try to import win32 API for background window capture
try:
    import win32gui
    import win32ui
    import win32con
except ImportError:
    win32gui = None
    win32ui = None
    win32con = None

class ScreenshotTool:
    def __init__(self, root):
        self.root = root
        self.root.title("截图工具 (Screenshot Tool)")
        self.root.geometry("652x600")
        
        # Config file path
        self.config_file = "screenshot_config.json"
        
        self.save_path = tk.StringVar()
        self.capture_mode = tk.StringVar(value="region") # region or window
        self.selected_window_title = tk.StringVar()
        self.hotkey_var = tk.StringVar(value="未设置")
        self.show_overlay = tk.BooleanVar(value=True)
        
        self.region_coords = None # (x1, y1, x2, y2)
        self.is_monitoring = False
        self.overlay_window = None
        self.recorded_keys = []
        self.is_recording_hotkey = False
        self.hotkey_confirmed = False
        
        # Load settings first, then setup UI
        self.load_settings()
        self.setup_ui()
        
        # Bind close event to save settings
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # Bind F5 key for start monitoring
        self.root.bind('<F5>', lambda e: self.toggle_monitoring())
        
        if not keyboard or not gw:
            messagebox.showwarning("缺少依赖", "请安装必要的库以获得完整功能:\npip install keyboard pygetwindow pillow pyautogui")

    def setup_ui(self):
        # 1. Save Path
        path_frame = tk.LabelFrame(self.root, text="1. 保存路径 (Save Path)", padx=10, pady=10)
        path_frame.pack(fill="x", padx=10, pady=5)
        
        tk.Entry(path_frame, textvariable=self.save_path, state="readonly").pack(side="left", fill="x", expand=True)
        tk.Button(path_frame, text="打开文件夹", command=self.open_folder).pack(side="right", padx=2)
        tk.Button(path_frame, text="选择路径", command=self.choose_directory).pack(side="right", padx=5)

        # 2. Capture Mode
        mode_frame = tk.LabelFrame(self.root, text="2. 截图范围 (Capture Range)", padx=10, pady=10)
        mode_frame.pack(fill="x", padx=10, pady=5)
        
        tk.Radiobutton(mode_frame, text="区域截图 (Region)", variable=self.capture_mode, value="region", command=self.update_mode_ui).pack(anchor="w")
        
        region_btn_frame = tk.Frame(mode_frame)
        region_btn_frame.pack(anchor="w", padx=20, pady=2)
        
        self.region_btn = tk.Button(region_btn_frame, text="框选区域", command=self.start_region_selection)
        self.region_btn.pack(side="left")
        
        self.cancel_region_btn = tk.Button(region_btn_frame, text="取消框选", command=self.cancel_region_selection)
        self.cancel_region_btn.pack(side="left", padx=5)
        
        self.region_label = tk.Label(mode_frame, text="未选择区域", fg="gray")
        self.region_label.pack(anchor="w", padx=20)
        
        self.overlay_check = tk.Checkbutton(mode_frame, text="显示选框提示", variable=self.show_overlay, command=self.toggle_overlay)
        self.overlay_check.pack(anchor="w", padx=20, pady=2)

        tk.Radiobutton(mode_frame, text="窗口截图 (Window)", variable=self.capture_mode, value="window", command=self.update_mode_ui).pack(anchor="w", pady=(10, 0))
        
        self.window_frame = tk.Frame(mode_frame)
        self.window_frame.pack(anchor="w", padx=20, fill="x")
        
        self.window_combo = ttk.Combobox(self.window_frame, textvariable=self.selected_window_title, state="readonly")
        self.window_combo.pack(side="left", fill="x", expand=True)
        tk.Button(self.window_frame, text="刷新窗口", command=self.refresh_windows).pack(side="right", padx=5)

        # 3. Settings & Monitor
        action_frame = tk.LabelFrame(self.root, text="3. 监控与截图 (Monitor & Capture)", padx=10, pady=10)
        action_frame.pack(fill="x", padx=10, pady=5)
        
        hk_frame = tk.Frame(action_frame)
        hk_frame.pack(fill="x", pady=5)
        tk.Label(hk_frame, text="快捷键 (Hotkey):").pack(side="left")
        self.hotkey_display = tk.Label(hk_frame, textvariable=self.hotkey_var, width=15, relief="sunken", bg="white")
        self.hotkey_display.pack(side="left", padx=5)
        
        # Create canvas for icon button
        self.icon_canvas = tk.Canvas(hk_frame, width=30, height=30, bg="white", highlightthickness=1, highlightbackground="gray")
        self.icon_canvas.pack(side="left", padx=5)
        self.icon_canvas.bind("<Button-1>", lambda e: self.start_record_hotkey())
        self.draw_square_icon()
        
        # Confirm button - placed after icon (styled like refresh button)
        self.confirm_btn = tk.Button(hk_frame, text="确认快捷键", command=self.confirm_hotkey, state="disabled")
        self.confirm_btn.pack(side="left", padx=5) 

        self.start_btn = tk.Button(action_frame, text="开始监视 (F5)", command=self.toggle_monitoring, bg="lightblue", height=2)
        self.start_btn.pack(fill="x", pady=10)
        

        self.update_mode_ui()
        
        # Update UI with loaded settings
        self.update_ui_from_settings()

    def update_mode_ui(self):
        mode = self.capture_mode.get()
        if mode == "region":
            self.region_btn.config(state="normal")
            self.window_combo.config(state="disabled")
        else:
            self.region_btn.config(state="disabled")
            self.window_combo.config(state="normal")
            # Auto-cancel existing region selection when switching to window mode
            self.cancel_region_selection()
            self.refresh_windows()

    def choose_directory(self):
        path = filedialog.askdirectory()
        if path:
            self.save_path.set(path)

    def open_folder(self):
        """Open the selected folder in file explorer"""
        folder_path = self.save_path.get()
        if folder_path and os.path.exists(folder_path):
            try:
                os.startfile(folder_path)
            except Exception as e:
                messagebox.showerror("错误", f"无法打开文件夹: {e}")
        else:
            messagebox.showwarning("提示", "请先选择有效的保存路径")

    def refresh_windows(self):
        if gw:
            windows = [w.title for w in gw.getAllWindows() if w.title]
            self.window_combo['values'] = windows
            if windows:
                self.window_combo.current(0)
        else:
            self.window_combo['values'] = ["需要安装 pygetwindow"]

    def cancel_region_selection(self):
        """Cancel region selection and clear overlay"""
        # Remove overlay if exists
        if self.overlay_window:
            self.overlay_window.destroy()
            self.overlay_window = None
        
        # Reset region coordinates
        self.region_coords = None
        
        # Update region label
        self.region_label.config(text="未选择区域", fg="gray")

    def start_region_selection(self):
        # Remove previous overlay if exists
        if self.overlay_window:
            self.overlay_window.destroy()
            self.overlay_window = None
            
        self.root.iconify() # Minimize main window
        time.sleep(0.2)
        
        # Create a transparent overlay
        self.sel_win = tk.Toplevel(self.root)
        self.sel_win.attributes("-fullscreen", True)
        self.sel_win.attributes("-alpha", 0.3)
        self.sel_win.attributes("-topmost", True)
        self.sel_win.config(bg="black")
        
        self.canvas = tk.Canvas(self.sel_win, cursor="cross", bg="grey11")
        self.canvas.pack(fill="both", expand=True)
        
        self.start_x = None
        self.start_y = None
        self.rect = None
        
        self.canvas.bind("<ButtonPress-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        self.canvas.bind("<Escape>", lambda e: self.cancel_selection())

    def on_mouse_down(self, event):
        self.start_x = event.x
        self.start_y = event.y
        self.rect = self.canvas.create_rectangle(self.start_x, self.start_y, 1, 1, outline='#FF0000', width=4)

    def on_mouse_drag(self, event):
        cur_x, cur_y = (event.x, event.y)
        self.canvas.coords(self.rect, self.start_x, self.start_y, cur_x, cur_y)

    def on_mouse_up(self, event):
        end_x, end_y = (event.x, event.y)
        
        x1 = min(self.start_x, end_x)
        y1 = min(self.start_y, end_y)
        x2 = max(self.start_x, end_x)
        y2 = max(self.start_y, end_y)
        
        if x2 - x1 > 5 and y2 - y1 > 5:
            self.region_coords = (x1, y1, x2 - x1, y2 - y1) # x, y, w, h
            self.region_label.config(text=f"已选择: ({x1}, {y1}, {x2-x1}x{y2-y1})", fg="green")
            
            # Create persistent overlay if enabled
            if self.show_overlay.get():
                self.create_overlay()
        
        self.sel_win.destroy()
        self.root.deiconify()

    def cancel_selection(self):
        self.sel_win.destroy()
        self.root.deiconify()

    def create_overlay(self):
        """Create a persistent overlay showing the selected region - only border, no fill"""
        if self.overlay_window:
            self.overlay_window.destroy()
        
        if not self.region_coords:
            return
            
        x, y, w, h = self.region_coords
        
        self.overlay_window = tk.Toplevel(self.root)
        self.overlay_window.overrideredirect(True)
        self.overlay_window.attributes("-topmost", True)
        self.overlay_window.geometry(f"{w}x{h}+{x}+{y}")
        
        # Make window transparent
        self.overlay_window.attributes("-transparentcolor", "white")
        
        # Create canvas with transparent background
        canvas = tk.Canvas(self.overlay_window, bg="white", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        
        # Draw only red border outline
        canvas.create_rectangle(0, 0, w-1, h-1, outline="#FF0000", width=3)
        
        # Try to make it click-through on Windows
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.overlay_window.winfo_id())
            styles = ctypes.windll.user32.GetWindowLongW(hwnd, -20)
            styles = styles | 0x80000 | 0x20
            ctypes.windll.user32.SetWindowLongW(hwnd, -20, styles)
        except:
            pass

    def toggle_overlay(self):
        """Toggle overlay visibility"""
        if self.show_overlay.get():
            self.create_overlay()
        else:
            if self.overlay_window:
                self.overlay_window.destroy()
                self.overlay_window = None

    def draw_square_icon(self):
        """Draw a small square icon (idle state)"""
        self.icon_canvas.delete("all")
        self.icon_canvas.create_rectangle(8, 8, 22, 22, outline="black", width=2)

    def draw_circle_icon(self):
        """Draw a red circle icon (recording state)"""
        self.icon_canvas.delete("all")
        self.icon_canvas.create_oval(8, 8, 22, 22, fill="red", outline="red")

    def show_notification(self, message):
        """Show a notification message at bottom-right corner of screen"""
        # Create notification window
        notif = tk.Toplevel(self.root)
        notif.overrideredirect(True)
        notif.attributes("-topmost", True)
        notif.attributes("-alpha", 0.9)
        
        # Create message with padding
        frame = tk.Frame(notif, bg="#2d2d2d", bd=2, relief="raised")
        frame.pack(fill="both", expand=True)
        
        label = tk.Label(frame, text=message, fg="white", bg="#2d2d2d", 
                        font=("Microsoft YaHei UI", 10), padx=20, pady=10)
        label.pack()
        
        # Position at bottom-right corner
        notif.update_idletasks()
        screen_width = notif.winfo_screenwidth()
        screen_height = notif.winfo_screenheight()
        notif_width = notif.winfo_width()
        notif_height = notif.winfo_height()
        
        x = screen_width - notif_width - 20
        y = screen_height - notif_height - 100
        notif.geometry(f"+{x}+{y}")
        
        # Auto-close after 1 second
        notif.after(1000, notif.destroy)

    def start_record_hotkey(self):
        """Start recording hotkey combination - triggered by clicking the button"""
        if self.is_recording_hotkey:
            return
            
        self.is_recording_hotkey = True
        self.recorded_keys = []
        self.hotkey_confirmed = False
        self.draw_circle_icon()
        self.hotkey_var.set("等待按键...")
        self.confirm_btn.config(state="disabled")
        
        if keyboard:
            # Record keys for 2 seconds or until 3 keys are pressed
            threading.Thread(target=self._record_keys, daemon=True).start()
        else:
            messagebox.showerror("错误", "缺少 keyboard 库")
            self.is_recording_hotkey = False
            self.draw_square_icon()

    def _record_keys(self):
        """Record key presses in background thread"""
        pressed_keys = set()
        
        def on_key_event(event):
            if event.event_type == "down" and event.name not in pressed_keys:
                pressed_keys.add(event.name)
                self.recorded_keys.append(event.name)
                
                # Stop after 3 keys
                if len(self.recorded_keys) >= 3:
                    return False  # Stop hook
        
        keyboard.hook(on_key_event)
        
        # Wait for keys or timeout (2 seconds)
        start_time = time.time()
        while len(self.recorded_keys) < 3 and time.time() - start_time < 2:
            time.sleep(0.1)
        
        keyboard.unhook_all()
        
        # Update UI on main thread
        self.root.after(0, self._finish_record_hotkey)

    def _finish_record_hotkey(self):
        """Finish recording and update UI - automatically save after 2 seconds"""
        if self.recorded_keys:
            hotkey_str = "+".join(self.recorded_keys)
            self.hotkey_var.set(hotkey_str)
            self.confirm_btn.config(state="normal")
        else:
            self.hotkey_var.set("未设置")
            self.confirm_btn.config(state="disabled")
        
        self.is_recording_hotkey = False
        self.draw_square_icon()

    def confirm_hotkey(self):
        """Confirm the recorded hotkey"""
        if self.recorded_keys:
            self.hotkey_confirmed = True
            self.confirm_btn.config(bg="lightgreen")
            messagebox.showinfo("成功", f"快捷键已确认: {self.hotkey_var.get()}\n现在可以开始监视了！")
        else:
            messagebox.showerror("错误", "请先记录快捷键")

    def toggle_monitoring(self):
        if not self.is_monitoring:
            # Start Monitoring
            if not self.save_path.get():
                messagebox.showerror("错误", "请先选择保存路径")
                return
            
            if self.capture_mode.get() == "region" and not self.region_coords:
                messagebox.showerror("错误", "请先框选截图区域")
                return
            
            if self.capture_mode.get() == "window" and not self.selected_window_title.get():
                messagebox.showerror("错误", "请先选择一个窗口")
                return

            if not keyboard:
                messagebox.showerror("错误", "缺少 keyboard 库，无法使用全局快捷键")
                return

            hotkey = self.hotkey_var.get()
            if hotkey == "未设置" or not hotkey or not self.hotkey_confirmed:
                messagebox.showerror("错误", "请先记录并确认快捷键")
                return

            self.is_monitoring = True
            self.start_btn.config(text="停止监视 (F5)", bg="salmon")
            
            try:
                keyboard.add_hotkey(hotkey, self.perform_capture)
                keyboard.add_hotkey('esc', self.stop_monitoring_from_key)
                self.show_notification(f"监视已启动\n快捷键: {hotkey} | ESC退出")
                self.root.iconify() # Minimize after setting up hotkeys
            except Exception as e:
                self.stop_monitoring()
                messagebox.showerror("错误", f"快捷键设置失败: {e}")
        else:
            self.stop_monitoring()

    def stop_monitoring(self):
        self.is_monitoring = False
        self.start_btn.config(text="开始监视 (F5)", bg="lightblue")
        if keyboard:
            keyboard.unhook_all()
        self.root.deiconify()
        
        # Close overlay when stopping monitoring
        if self.overlay_window:
            self.overlay_window.destroy()
            self.overlay_window = None

    def stop_monitoring_from_key(self):
        # Called from a separate thread by keyboard library
        self.root.after(0, self.stop_monitoring)

    def perform_capture(self):
        if not self.is_monitoring:
            return
            
        save_dir = self.save_path.get()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = os.path.join(save_dir, f"screenshot_{timestamp}.png")
        
        try:
            if self.capture_mode.get() == "region":
                x, y, w, h = self.region_coords
                # ImageGrab.grab(bbox=(x, y, x+w, y+h))
                screenshot = pyautogui.screenshot(region=(x, y, w, h))
                screenshot.save(filename)
                print(f"Saved region: {filename}")
                self.root.after(0, lambda: self.show_notification("截图已保存 ✓"))
                
            elif self.capture_mode.get() == "window":
                title = self.selected_window_title.get()
                if gw:
                    wins = gw.getWindowsWithTitle(title)
                    if wins:
                        win = wins[0]
                        # Capture window even if it's in background
                        try:
                            # Try using win32 API for background capture
                            import win32gui
                            import win32ui
                            import win32con
                            from PIL import Image
                            
                            hwnd = win32gui.FindWindow(None, title)
                            if hwnd:
                                left, top, right, bottom = win32gui.GetWindowRect(hwnd)
                                width = right - left
                                height = bottom - top
                                
                                hwndDC = win32gui.GetWindowDC(hwnd)
                                mfcDC = win32ui.CreateDCFromHandle(hwndDC)
                                saveDC = mfcDC.CreateCompatibleDC()
                                
                                saveBitMap = win32ui.CreateBitmap()
                                saveBitMap.CreateCompatibleBitmap(mfcDC, width, height)
                                saveDC.SelectObject(saveBitMap)
                                
                                # PrintWindow captures even if window is behind others
                                result = win32gui.PrintWindow(hwnd, saveDC.GetSafeHdc(), 3)
                                
                                bmpinfo = saveBitMap.GetInfo()
                                bmpstr = saveBitMap.GetBitmapBits(True)
                                
                                screenshot = Image.frombuffer(
                                    'RGB',
                                    (bmpinfo['bmWidth'], bmpinfo['bmHeight']),
                                    bmpstr, 'raw', 'BGRX', 0, 1)
                                
                                win32gui.DeleteObject(saveBitMap.GetHandle())
                                saveDC.DeleteDC()
                                mfcDC.DeleteDC()
                                win32gui.ReleaseDC(hwnd, hwndDC)
                                
                                screenshot.save(filename)
                                print(f"Saved window (background): {filename}")
                                self.root.after(0, lambda: self.show_notification("截图已保存 ✓"))
                            else:
                                raise Exception("Window handle not found")
                        except Exception as bg_error:
                            # Fallback to regular screenshot if win32 fails
                            print(f"Background capture failed, using fallback: {bg_error}")
                            x, y, w, h = win.left, win.top, win.width, win.height
                            screenshot = pyautogui.screenshot(region=(x, y, w, h))
                            screenshot.save(filename)
                            print(f"Saved window (fallback): {filename}")
                            self.root.after(0, lambda: self.show_notification("截图已保存 ✓"))
                    else:
                        print(f"Window '{title}' not found")
        except Exception as e:
            print(f"Capture failed: {e}")
            # Be careful showing messagebox in hotkey callback, can block

    def load_settings(self):
        """Load settings from config file"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                
                # Load basic settings
                self.save_path.set(config.get('save_path', ''))
                self.capture_mode.set(config.get('capture_mode', 'region'))
                self.selected_window_title.set(config.get('selected_window_title', ''))
                self.show_overlay.set(config.get('show_overlay', True))
                
                # Load hotkey settings
                hotkey = config.get('hotkey', '未设置')
                self.hotkey_var.set(hotkey)
                self.recorded_keys = config.get('recorded_keys', [])
                self.hotkey_confirmed = config.get('hotkey_confirmed', False)
                
                # Don't load region coordinates - always start fresh
                self.region_coords = None
        except Exception as e:
            print(f"Failed to load settings: {e}")

    def save_settings(self):
        """Save current settings to config file"""
        try:
            config = {
                'save_path': self.save_path.get(),
                'capture_mode': self.capture_mode.get(),
                'selected_window_title': self.selected_window_title.get(),
                'show_overlay': self.show_overlay.get(),
                'hotkey': self.hotkey_var.get(),
                'recorded_keys': self.recorded_keys,
                'hotkey_confirmed': self.hotkey_confirmed,
# Don't save region coordinates - always start fresh
            }
            
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Failed to save settings: {e}")

    def update_ui_from_settings(self):
        """Update UI elements after loading settings"""
        # Update confirm button color based on hotkey confirmation status
        if self.hotkey_confirmed:
            self.confirm_btn.config(bg="lightgreen", state="normal")
        else:
            # Use default styling when not confirmed (like refresh button)
            if self.recorded_keys:
                self.confirm_btn.config(state="normal")
            else:
                self.confirm_btn.config(state="disabled")
        
        # Region coordinates are not restored - always start fresh

    def on_closing(self):
        """Handle window close event"""
        self.save_settings()
        self.root.destroy()
            
if __name__ == "__main__":
    root = tk.Tk()
    app = ScreenshotTool(root)
    root.mainloop()
