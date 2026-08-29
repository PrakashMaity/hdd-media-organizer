import os
import shutil
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import psutil
from pathlib import Path

IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif",
    ".webp", ".heic", ".heif", ".raw", ".cr2", ".nef", ".arw",
    ".dng", ".svg"
}

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".mov", ".avi", ".wmv", ".flv", ".webm",
    ".m4v", ".3gp", ".mpeg", ".mpg", ".vob"
}

def get_unique_filepath(dest_dir, filename):
    """
    Returns a unique path in dest_dir for the given filename.
    If the file exists, appends _1, _2, etc. to the stem.
    """
    dest_path = Path(dest_dir) / filename
    if not dest_path.exists():
        return dest_path
    
    stem = dest_path.stem
    suffix = dest_path.suffix
    counter = 1
    
    while True:
        new_name = f"{stem}_{counter}{suffix}"
        new_path = Path(dest_dir) / new_name
        if not new_path.exists():
            return new_path
        counter += 1

def get_drives():
    """
    Scans for mounted drives and partitions using psutil.
    Returns a list of dictionaries with drive info, sorting removable drives first.
    """
    drives = []
    # all=False ignores pseudo-filesystems (like procfs) on Unix
    partitions = psutil.disk_partitions(all=False)
    
    for p in partitions:
        # Skip optical drives or unmounted/unreadable partitions
        if 'cdrom' in p.opts or p.fstype == '':
            continue
            
        try:
            usage = psutil.disk_usage(p.mountpoint)
            total_gb = usage.total / (1024 ** 3)
            free_gb = usage.free / (1024 ** 3)
            
            is_removable = False
            
            # Simple heuristic for removable drives
            if os.name == 'nt' and 'removable' in p.opts.lower():
                is_removable = True
            elif 'Volumes' in p.mountpoint or 'media' in p.mountpoint or 'mnt' in p.mountpoint:
                is_removable = True
            
            label = "External/Removable" if is_removable else "Local Drive"
            
            drives.append({
                "mountpoint": p.mountpoint,
                "fstype": p.fstype,
                "total_gb": total_gb,
                "free_gb": free_gb,
                "is_removable": is_removable,
                "display": f"{p.mountpoint} ({label}) - {p.fstype} | {free_gb:.1f}GB free of {total_gb:.1f}GB"
            })
        except (PermissionError, OSError):
            continue
            
    # Sort removable drives so they appear first in the dropdown
    drives.sort(key=lambda x: not x["is_removable"])
    return drives

class MediaOrganizerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Media Organizer")
        self.geometry("750x650")
        self.configure(padx=10, pady=10)
        
        self.drives = []
        self.selected_drive = tk.StringVar()
        self.dest_folder = tk.StringVar()
        self.transfer_mode = tk.StringVar(value="Copy")
        self.is_processing = False
        
        self.setup_ui()
        self.refresh_drives()
        
    def setup_ui(self):
        # 1. Drive Selection Frame
        frame_drive = ttk.LabelFrame(self, text="Source Drive/Folder Selection")
        frame_drive.pack(fill=tk.X, pady=5)
        
        self.drive_combo = ttk.Combobox(frame_drive, textvariable=self.selected_drive, width=55)
        self.drive_combo.pack(side=tk.LEFT, padx=10, pady=10)
        
        btn_browse_src = ttk.Button(frame_drive, text="Browse Folder...", command=self.browse_source)
        btn_browse_src.pack(side=tk.LEFT, padx=5, pady=10)
        
        btn_refresh = ttk.Button(frame_drive, text="↻ Refresh Drives", command=self.refresh_drives)
        btn_refresh.pack(side=tk.LEFT, padx=5, pady=10)
        
        # 2. Destination & Options Frame
        frame_dest = ttk.LabelFrame(self, text="Destination & Options")
        frame_dest.pack(fill=tk.X, pady=5)
        
        ttk.Label(frame_dest, text="Destination:").grid(row=0, column=0, padx=10, pady=10, sticky=tk.W)
        self.entry_dest = ttk.Entry(frame_dest, textvariable=self.dest_folder, width=55)
        self.entry_dest.grid(row=0, column=1, padx=10, pady=10, sticky=tk.W)
        
        btn_browse = ttk.Button(frame_dest, text="Browse...", command=self.browse_dest)
        btn_browse.grid(row=0, column=2, padx=10, pady=10)
        
        ttk.Label(frame_dest, text="Transfer Mode:").grid(row=1, column=0, padx=10, pady=10, sticky=tk.W)
        
        frame_radio = ttk.Frame(frame_dest)
        frame_radio.grid(row=1, column=1, sticky=tk.W, padx=10, pady=10)
        
        ttk.Radiobutton(frame_radio, text="Copy (Safe, non-destructive)", variable=self.transfer_mode, value="Copy").pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(frame_radio, text="Move (Frees source space)", variable=self.transfer_mode, value="Move").pack(side=tk.LEFT, padx=5)
        
        # 3. Progress & Log Frame
        frame_log = ttk.LabelFrame(self, text="Progress & Log")
        frame_log.pack(fill=tk.BOTH, expand=True, pady=5)
        
        self.progress_var = tk.DoubleVar()
        self.progress_bar = ttk.Progressbar(frame_log, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(fill=tk.X, padx=10, pady=10)
        
        self.text_log = scrolledtext.ScrolledText(frame_log, state=tk.DISABLED, height=15)
        self.text_log.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # 4. Action Frame
        frame_action = ttk.Frame(self)
        frame_action.pack(fill=tk.X, pady=5)
        
        self.btn_start = ttk.Button(frame_action, text="Start Organizer", command=self.start_processing)
        self.btn_start.pack(side=tk.RIGHT, padx=10)
        
    def log(self, message):
        """Thread-safe logging using .after"""
        self.after(0, self._append_log, message)
        
    def _append_log(self, message):
        self.text_log.configure(state=tk.NORMAL)
        self.text_log.insert(tk.END, message + "\n")
        self.text_log.see(tk.END)
        self.text_log.configure(state=tk.DISABLED)
        
    def refresh_drives(self):
        self.drives = get_drives()
        display_names = [d["display"] for d in self.drives]
        self.drive_combo['values'] = display_names
        
        if display_names:
            self.drive_combo.current(0)
            self.log(f"Detected {len(display_names)} drives. Auto-selected first drive.")
        else:
            self.selected_drive.set("")
            self.log("No drives detected.")
            
    def browse_source(self):
        folder = filedialog.askdirectory(title="Select Source Folder")
        if folder:
            self.selected_drive.set(folder)
            
    def browse_dest(self):
        folder = filedialog.askdirectory(title="Select Destination Folder")
        if folder:
            self.dest_folder.set(folder)
            
    def start_processing(self):
        if self.is_processing:
            return
            
        source_idx = self.drive_combo.current()
        # If user selected from dropdown, get the mountpoint. Otherwise use the typed/browsed path.
        if source_idx != -1:
            source_dir = self.drives[source_idx]["mountpoint"]
        else:
            source_dir = self.selected_drive.get()
            
        if not source_dir or not os.path.exists(source_dir):
            messagebox.showerror("Error", "Please select a valid source folder or drive.")
            return
        dest_dir = self.dest_folder.get()
        
        if not dest_dir:
            messagebox.showerror("Error", "Please select a destination folder.")
            return
            
        if not os.path.exists(dest_dir):
            messagebox.showerror("Error", "Destination folder does not exist.")
            return
            
        # Prevent selecting the exact same path
        if Path(source_dir).resolve() == Path(dest_dir).resolve():
            messagebox.showerror("Error", "Source and Destination cannot be the exact same directory.")
            return
            
        self.is_processing = True
        self.btn_start.config(state=tk.DISABLED)
        self.progress_var.set(0)
        self.text_log.configure(state=tk.NORMAL)
        self.text_log.delete(1.0, tk.END)
        self.text_log.configure(state=tk.DISABLED)
        
        mode = self.transfer_mode.get()
        self.log(f"Starting {mode} operation from '{source_dir}' to '{dest_dir}'...")
        
        # Start background thread to keep UI responsive
        thread = threading.Thread(target=self.process_files, args=(source_dir, dest_dir, mode), daemon=True)
        thread.start()
        
    def process_files(self, source_dir, dest_dir, mode):
        # Setup destination subfolders
        img_dest = Path(dest_dir) / "Images"
        vid_dest = Path(dest_dir) / "Videos"
        
        try:
            img_dest.mkdir(exist_ok=True)
            vid_dest.mkdir(exist_ok=True)
        except Exception as e:
            self.log(f"Error creating destination folders: {e}")
            self.finish_processing(0, 0, False)
            return

        source_path = Path(source_dir).resolve()
        dest_path = Path(dest_dir).resolve()

        # Phase 1: Scan and count files
        self.log("Scanning drive to index files (this might take a moment depending on drive size)...")
        media_files = []
        
        try:
            for root, dirs, files in os.walk(source_dir):
                try:
                    current_root = Path(root).resolve()
                    # Skip the destination folder to prevent infinite loops if dest is inside source
                    if current_root == dest_path or current_root.is_relative_to(dest_path):
                        self.log(f"Skipping destination path during scan: {current_root}")
                        dirs[:] = []
                        continue
                except AttributeError:
                    # Fallback for Python < 3.9 where is_relative_to is not available
                    if dest_path.parts == current_root.parts[:len(dest_path.parts)]:
                        self.log(f"Skipping destination path during scan: {current_root}")
                        dirs[:] = []
                        continue
                except Exception as e:
                    pass
                
                for file in files:
                    ext = Path(file).suffix.lower()
                    if ext in IMAGE_EXTENSIONS:
                        media_files.append((os.path.join(root, file), 'image'))
                    elif ext in VIDEO_EXTENSIONS:
                        media_files.append((os.path.join(root, file), 'video'))
        except Exception as e:
            self.log(f"Error during scan: {e}")
            
        total_files = len(media_files)
        self.log(f"Found {total_files} media files to process.")
        
        if total_files == 0:
            self.finish_processing(0, 0, True)
            return
            
        images_processed = 0
        videos_processed = 0
        errors = 0
        
        current_processing_dir = None
        
        # Phase 2: Process files
        for idx, (filepath, ftype) in enumerate(media_files):
            try:
                src_path = Path(filepath)
                parent_dir = src_path.parent
                
                if current_processing_dir != parent_dir:
                    current_processing_dir = parent_dir
                    self.log(f"\n📁 Processing folder: {current_processing_dir}")
                
                # Determine dest folder
                target_dir = img_dest if ftype == 'image' else vid_dest
                    
                # Handle filename collision gracefully
                unique_dest_path = get_unique_filepath(target_dir, src_path.name)
                
                # Perform Copy or Move
                if mode == "Copy":
                    shutil.copy2(src_path, unique_dest_path)
                    self.log(f"Copied: {src_path.name} -> {unique_dest_path.name}")
                else:
                    shutil.move(src_path, unique_dest_path)
                    self.log(f"Moved: {src_path.name} -> {unique_dest_path.name}")
                    
                if ftype == 'image':
                    images_processed += 1
                else:
                    videos_processed += 1
                    
            except PermissionError:
                self.log(f"Permission denied: {filepath}")
                errors += 1
            except OSError as e:
                self.log(f"OS Error for {filepath}: {e}")
                errors += 1
            except Exception as e:
                self.log(f"Error processing {filepath}: {e}")
                errors += 1
                
            # Update progress bar every 10 files or on the last file to reduce UI thread strain
            if idx % 10 == 0 or idx == total_files - 1:
                progress = ((idx + 1) / total_files) * 100
                self.after(0, self.progress_var.set, progress)
            
        # Conclude operations on the main thread
        self.after(0, self.finish_processing, images_processed, videos_processed, True, errors)

    def finish_processing(self, images, videos, success, errors=0):
        self.is_processing = False
        self.btn_start.config(state=tk.NORMAL)
        self.progress_var.set(100 if success else 0)
        
        if success:
            msg = f"Processing complete!\n\nImages processed: {images}\nVideos processed: {videos}"
            if errors > 0:
                msg += f"\n\nErrors encountered: {errors}\nCheck the log for details."
            self.log("Process finished.")
            messagebox.showinfo("Summary", msg)
        else:
            messagebox.showerror("Error", "Process failed or was interrupted. Check the log.")

if __name__ == "__main__":
    app = MediaOrganizerApp()
    app.mainloop()
