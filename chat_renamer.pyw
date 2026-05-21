"""
Chat Renamer - GUI tool for managing Claude Code chat titles.
Maintains a persistent registry of custom titles that survive token compaction.

Run: pythonw chat_renamer.pyw (or double-click)
"""
import tkinter as tk
from tkinter import ttk, messagebox
import json, os, glob, sys, sqlite3

CHATS_PATH = os.path.join(os.path.expanduser('~'), '.claude', 'projects',
    f'C--Users-{os.getenv("USERNAME", "user")}')
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REGISTRY_PATH = os.path.join(SCRIPT_DIR, 'chat_registry.json')
SHORTCUT_NAME = 'Claude Chat Renamer.lnk'
FIRST_RUN_FLAG = os.path.join(SCRIPT_DIR, '.first_run_done')

def find_vscdb_path():
    """Find VS Code's workspace state.vscdb that contains the session cache."""
    ws_root = os.path.join(os.path.expanduser('~'),
        'AppData', 'Roaming', 'Code', 'User', 'workspaceStorage')
    if not os.path.isdir(ws_root):
        return None
    # Find the workspace that has Claude Code sessions
    for d in os.listdir(ws_root):
        db_path = os.path.join(ws_root, d, 'state.vscdb')
        if os.path.exists(db_path):
            try:
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                cur.execute("SELECT 1 FROM ItemTable WHERE key='agentSessions.model.cache' LIMIT 1")
                if cur.fetchone():
                    conn.close()
                    return db_path
                conn.close()
            except:
                pass
    return None

def update_vscdb_cache(title_map):
    """Update VS Code's SQLite session cache with correct titles.
    Fixes BOTH state.vscdb and state.vscdb.backup to prevent
    VS Code from restoring stale titles from backup on startup.
    title_map: dict of {session_id: display_title}"""
    ws_root = os.path.join(os.path.expanduser('~'),
        'AppData', 'Roaming', 'Code', 'User', 'workspaceStorage')
    if not os.path.isdir(ws_root):
        return 0
    total_changed = 0
    for ws_dir in os.listdir(ws_root):
        for db_name in ['state.vscdb', 'state.vscdb.backup']:
            db_path = os.path.join(ws_root, ws_dir, db_name)
            if not os.path.exists(db_path):
                continue
            try:
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                cur.execute("SELECT value FROM ItemTable WHERE key='agentSessions.model.cache'")
                row = cur.fetchone()
                if not row:
                    conn.close()
                    continue
                data = json.loads(row[0])
                changed = 0
                for entry in data:
                    resource = entry.get('resource', '')
                    if 'claude-code:/' in resource:
                        sid = resource.split('claude-code:/')[1]
                        if sid in title_map:
                            new_label = title_map[sid]
                            if entry.get('label') != new_label:
                                entry['label'] = new_label
                                entry['tooltip'] = f'Claude Code session: {new_label}'
                                changed += 1
                if changed:
                    cur.execute("UPDATE ItemTable SET value=? WHERE key='agentSessions.model.cache'",
                                (json.dumps(data),))
                    conn.commit()
                    total_changed += changed
                conn.close()
            except:
                pass
    return total_changed

def get_desktop_path():
    return os.path.join(os.path.expanduser('~'), 'Desktop')

def get_shortcut_path():
    return os.path.join(get_desktop_path(), SHORTCUT_NAME)

def shortcut_exists():
    return os.path.exists(get_shortcut_path())

def create_shortcut():
    """Create a desktop shortcut using Windows COM."""
    try:
        import subprocess
        pythonw = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
        if not os.path.exists(pythonw):
            pythonw = sys.executable
        script = os.path.abspath(__file__)
        ps_cmd = f'''
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut("{get_shortcut_path()}")
$sc.TargetPath = "{pythonw}"
$sc.Arguments = "{script}"
$sc.WorkingDirectory = "{SCRIPT_DIR}"
$sc.IconLocation = "C:\\Windows\\System32\\shell32.dll,21"
$sc.Description = "Claude Code Chat Renamer"
$sc.Save()
'''
        subprocess.run(['powershell', '-Command', ps_cmd],
                       capture_output=True, timeout=10)
        return shortcut_exists()
    except Exception:
        return False

def remove_shortcut():
    """Remove the desktop shortcut."""
    path = get_shortcut_path()
    if os.path.exists(path):
        os.remove(path)
        return True
    return False

# ── Registry I/O ──────────────────────────────────────────────
def load_registry():
    if os.path.exists(REGISTRY_PATH):
        with open(REGISTRY_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_registry(reg):
    with open(REGISTRY_PATH, 'w', encoding='utf-8') as f:
        json.dump(reg, f, indent=2, ensure_ascii=False)

# ── Chat file operations ─────────────────────────────────────
def get_current_title(sid):
    fpath = os.path.join(CHATS_PATH, f'{sid}.jsonl')
    if not os.path.exists(fpath):
        return None
    last_custom = None
    last_ai = None
    with open(fpath, 'r', encoding='utf-8') as f:
        for line in f:
            try:
                d = json.loads(line)
                if d.get('type') == 'custom-title':
                    last_custom = d.get('customTitle', '')
                elif d.get('type') == 'ai-title':
                    last_ai = d.get('aiTitle', '')
            except:
                pass
    return last_custom or last_ai

def apply_title(sid, new_title):
    """Strip ALL ai-title AND custom-title lines, then append
    both at the end. custom-title takes priority in VS Code."""
    fpath = os.path.join(CHATS_PATH, f'{sid}.jsonl')
    if not os.path.exists(fpath):
        return False
    lines = open(fpath, 'r', encoding='utf-8').readlines()
    new_lines = []
    for line in lines:
        try:
            d = json.loads(line)
            if d.get('type') in ('ai-title', 'custom-title'):
                continue  # strip ALL title lines
            new_lines.append(line)
        except:
            new_lines.append(line)
    # Append both title types at the end
    new_lines.append(json.dumps({
        "type": "custom-title", "sessionId": sid, "customTitle": new_title
    }) + '\n')
    new_lines.append(json.dumps({
        "type": "ai-title", "sessionId": sid, "aiTitle": new_title
    }) + '\n')
    with open(fpath, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    os.utime(fpath, None)
    return True

def apply_all_from_registry():
    """Apply all titles from registry to both jsonl files and VS Code cache."""
    reg = load_registry()
    changed = 0
    title_map = {}
    for sid, info in reg.items():
        title = info.get('title', '')
        fav = info.get('favorite', False)
        display = f'* {title}' if fav else title
        title_map[sid] = display
        if apply_title(sid, display):
            changed += 1
    # Also update VS Code's SQLite cache
    cache_fixes = update_vscdb_cache(title_map)
    return changed, cache_fixes

# ── GUI ───────────────────────────────────────────────────────
class ChatRenamer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('Claude Chat Renamer')
        self.geometry('820x650')
        self.configure(bg='#1a1a2e')
        self.registry = load_registry()

        style = ttk.Style()
        style.theme_use('clam')
        style.configure('TLabel', background='#1a1a2e', foreground='#e0e0e0',
                        font=('Segoe UI', 10))
        style.configure('Header.TLabel', font=('Segoe UI', 14, 'bold'),
                        foreground='#00d4aa')
        style.configure('Info.TLabel', font=('Segoe UI', 9), foreground='#888888')
        style.configure('Treeview', background='#16213e', foreground='#e0e0e0',
                        fieldbackground='#16213e', font=('Consolas', 9), rowheight=22)
        style.configure('Treeview.Heading', font=('Segoe UI', 9, 'bold'),
                        background='#0f3460', foreground='#e0e0e0')
        style.map('Treeview', background=[('selected', '#0f3460')])

        # Header
        ttk.Label(self, text='Claude Code Chat Renamer',
                  style='Header.TLabel').pack(pady=(10, 2))
        ttk.Label(self, text='For best results, close VS Code before renaming, then reopen.',
                  style='Info.TLabel').pack(pady=(0, 2))

        # Warning bar
        warn_frame = tk.Frame(self, bg='#e94560', padx=10, pady=4)
        warn_frame.pack(fill='x', padx=15, pady=(0, 8))
        tk.Label(warn_frame,
                 text='\u26a0  VS Code must be fully closed before renaming. '
                      'It caches titles in memory and will overwrite changes.',
                 bg='#e94560', fg='#ffffff', font=('Segoe UI', 9, 'bold')
                 ).pack()

        # Input frame
        input_frame = tk.Frame(self, bg='#16213e', padx=15, pady=10)
        input_frame.pack(fill='x', padx=15, pady=5)

        tk.Label(input_frame, text='Chat ID:', bg='#16213e', fg='#e0e0e0',
                 font=('Segoe UI', 10)).grid(row=0, column=0, sticky='w', pady=3)
        self.id_var = tk.StringVar()
        self.id_entry = tk.Entry(input_frame, textvariable=self.id_var, width=45,
                                 bg='#1a1a2e', fg='#e0e0e0',
                                 insertbackground='#e0e0e0',
                                 font=('Consolas', 10))
        self.id_entry.grid(row=0, column=1, padx=(10, 0), pady=3, sticky='ew')

        tk.Label(input_frame, text='New Title:', bg='#16213e', fg='#e0e0e0',
                 font=('Segoe UI', 10)).grid(row=1, column=0, sticky='w', pady=3)
        self.title_var = tk.StringVar()
        self.title_entry = tk.Entry(input_frame, textvariable=self.title_var,
                                    width=45, bg='#1a1a2e', fg='#e0e0e0',
                                    insertbackground='#e0e0e0',
                                    font=('Consolas', 10))
        self.title_entry.grid(row=1, column=1, padx=(10, 0), pady=3, sticky='ew')

        self.fav_var = tk.BooleanVar(value=False)
        tk.Checkbutton(input_frame, text='Favorite (*)', variable=self.fav_var,
                       bg='#16213e', fg='#00d4aa', selectcolor='#1a1a2e',
                       activebackground='#16213e', font=('Segoe UI', 10)
                       ).grid(row=2, column=1, sticky='w', padx=(10, 0), pady=3)
        input_frame.columnconfigure(1, weight=1)

        # Action buttons
        btn_frame = tk.Frame(self, bg='#1a1a2e')
        btn_frame.pack(fill='x', padx=15, pady=5)

        tk.Button(btn_frame, text='Rename & Register', command=self.do_rename,
                  bg='#00d4aa', fg='#1a1a2e', font=('Segoe UI', 10, 'bold'),
                  padx=15, pady=5, cursor='hand2').pack(side='left', padx=3)
        tk.Button(btn_frame, text='Apply All', command=self.do_apply_all,
                  bg='#0f3460', fg='#e0e0e0', font=('Segoe UI', 10, 'bold'),
                  padx=15, pady=5, cursor='hand2').pack(side='left', padx=3)
        tk.Button(btn_frame, text='Remove Selected', command=self.do_remove,
                  bg='#e94560', fg='#e0e0e0', font=('Segoe UI', 10, 'bold'),
                  padx=15, pady=5, cursor='hand2').pack(side='left', padx=3)
        tk.Button(btn_frame, text='Refresh', command=self.refresh_list,
                  bg='#16213e', fg='#e0e0e0', font=('Segoe UI', 10),
                  padx=15, pady=5, cursor='hand2').pack(side='right', padx=3)

        # Registry list
        ttk.Label(self, text='Registered Chats (persistent titles)',
                  style='TLabel').pack(anchor='w', padx=15, pady=(10, 3))
        tree_frame = tk.Frame(self, bg='#1a1a2e')
        tree_frame.pack(fill='both', expand=True, padx=15, pady=(0, 5))

        cols = ('fav', 'title', 'sid', 'current')
        self.tree = ttk.Treeview(tree_frame, columns=cols,
                                 show='headings', height=15)
        self.tree.heading('fav', text='*')
        self.tree.heading('title', text='Registered Title')
        self.tree.heading('sid', text='Chat ID')
        self.tree.heading('current', text='Current Title (in file)')
        self.tree.column('fav', width=30, anchor='center')
        self.tree.column('title', width=250)
        self.tree.column('sid', width=280)
        self.tree.column('current', width=220)

        scrollbar = ttk.Scrollbar(tree_frame, orient='vertical',
                                  command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

        # ── Utility bar (bottom, subtle) ──────────────────────
        util_frame = tk.Frame(self, bg='#12122a')
        util_frame.pack(fill='x', side='bottom', padx=0, pady=0)

        tk.Button(util_frame, text='Create Desktop Shortcut',
                  command=self.do_create_shortcut,
                  bg='#12122a', fg='#666666', font=('Segoe UI', 8),
                  bd=0, cursor='hand2', activeforeground='#aaaaaa',
                  activebackground='#12122a').pack(side='left', padx=10, pady=4)
        tk.Button(util_frame, text='Uninstall',
                  command=self.do_uninstall,
                  bg='#12122a', fg='#666666', font=('Segoe UI', 8),
                  bd=0, cursor='hand2', activeforeground='#e94560',
                  activebackground='#12122a').pack(side='right', padx=10, pady=4)

        self.refresh_list()
        self.after(100, self.check_first_run)

    # ── First-run shortcut offer ──────────────────────────────
    def check_first_run(self):
        if os.path.exists(FIRST_RUN_FLAG):
            return
        if shortcut_exists():
            # Shortcut already exists, mark as done
            with open(FIRST_RUN_FLAG, 'w') as f:
                f.write('done')
            return
        result = messagebox.askyesno('Desktop Shortcut',
            'Would you like to create a desktop shortcut\n'
            'for Claude Chat Renamer?\n\n'
            'You can always do this later from the bottom\n'
            'of the window.')
        if result:
            if create_shortcut():
                messagebox.showinfo('Shortcut Created',
                    'Desktop shortcut created successfully.')
            else:
                messagebox.showwarning('Failed',
                    'Could not create shortcut.\n'
                    'You can create one manually.')
        with open(FIRST_RUN_FLAG, 'w') as f:
            f.write('done')

    def do_create_shortcut(self):
        if shortcut_exists():
            messagebox.showinfo('Exists',
                'Desktop shortcut already exists.')
            return
        if create_shortcut():
            messagebox.showinfo('Done', 'Desktop shortcut created.')
        else:
            messagebox.showwarning('Failed',
                'Could not create shortcut.')

    def do_uninstall(self):
        result = messagebox.askyesno('Uninstall',
            'This will remove:\n'
            '  - Desktop shortcut\n'
            '  - Chat registry (your registered titles)\n'
            '  - First-run flag\n\n'
            'Your chat files will NOT be modified.\n\n'
            'Continue?')
        if not result:
            return
        removed = []
        if remove_shortcut():
            removed.append('Desktop shortcut')
        if os.path.exists(REGISTRY_PATH):
            os.remove(REGISTRY_PATH)
            removed.append('Chat registry')
        if os.path.exists(FIRST_RUN_FLAG):
            os.remove(FIRST_RUN_FLAG)
            removed.append('First-run flag')
        summary = '\n'.join(f'  - {r}' for r in removed) if removed else '  (nothing to remove)'
        messagebox.showinfo('Uninstall Complete',
            f'Removed:\n{summary}\n\n'
            f'To fully uninstall:\n'
            f'  pip uninstall claude-chat-renamer\n'
            f'  (or delete this script manually)')
        self.refresh_list()

    # ── Existing methods ──────────────────────────────────────
    def on_select(self, event):
        sel = self.tree.selection()
        if sel:
            vals = self.tree.item(sel[0], 'values')
            self.id_var.set(vals[2])
            self.title_var.set(vals[1])
            self.fav_var.set(vals[0] == '*')

    def refresh_list(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.registry = load_registry()
        for sid, info in self.registry.items():
            title = info.get('title', '')
            fav = '*' if info.get('favorite', False) else ''
            current = get_current_title(sid) or '(file missing)'
            self.tree.insert('', 'end', values=(fav, title, sid, current))

    def do_rename(self):
        sid = self.id_var.get().strip()
        title = self.title_var.get().strip()
        if not sid or not title:
            messagebox.showwarning('Missing',
                'Enter both Chat ID and Title.')
            return
        fpath = os.path.join(CHATS_PATH, f'{sid}.jsonl')
        if not os.path.exists(fpath):
            messagebox.showerror('Not Found',
                f'No chat file found for ID:\n{sid}')
            return
        fav = self.fav_var.get()
        display = f'* {title}' if fav else title
        apply_title(sid, display)
        update_vscdb_cache({sid: display})
        self.registry[sid] = {'title': title, 'favorite': fav}
        save_registry(self.registry)
        self.refresh_list()
        messagebox.showinfo('Done',
            f'Renamed to: {display}\n\n'
            f'If VS Code was open, close and reopen it\n'
            f'to see the change.')

    def do_apply_all(self):
        files_changed, cache_fixes = apply_all_from_registry()
        self.refresh_list()
        messagebox.showinfo('Applied',
            f'{files_changed} files updated, {cache_fixes} VS Code cache entries fixed.\n\n'
            f'If VS Code was open, close and reopen it\n'
            f'to see changes.')

    def do_remove(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning('Select',
                'Select a chat to remove from registry.')
            return
        vals = self.tree.item(sel[0], 'values')
        sid = vals[2]
        if sid in self.registry:
            del self.registry[sid]
            save_registry(self.registry)
        self.refresh_list()

# ── CLI mode: apply_all when run with --apply flag ───────────
if __name__ == '__main__':
    if '--apply' in sys.argv:
        files_changed, cache_fixes = apply_all_from_registry()
        print(f'{files_changed} files updated, {cache_fixes} VS Code cache entries fixed.')
    else:
        app = ChatRenamer()
        app.mainloop()
