import tkinter as tk
from tkinter import messagebox, ttk
import sqlite3
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from datetime import datetime
import threading
import speech_recognition as sr
import re

DB_FILE = "expenses.db"

# --------------------- DB SETUP ---------------------
def init_db():
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()

    # Users table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password TEXT
        )
    """)
    cur.execute("INSERT OR IGNORE INTO users (username, password) VALUES ('admin', '1234')")

    # Expenses table (include date column)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amount REAL,
            category TEXT,
            description TEXT,
            date TEXT
        )
    """)

    # Budget table
    cur.execute("""
        CREATE TABLE IF NOT EXISTS budget (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            month TEXT UNIQUE,
            amount REAL
        )
    """)

    conn.commit()
    conn.close()


# ------------------ Speech helper (runs in thread) ------------------
recognizer = sr.Recognizer()

def recognize_once(callback, timeout=5, phrase_time_limit=6, show_errors=True):
    """
    Listen once from microphone in a background thread and call callback(text or None).
    """
    def worker():
        try:
            with sr.Microphone() as source:
                recognizer.adjust_for_ambient_noise(source, duration=0.4)
                audio = recognizer.listen(source, timeout=timeout, phrase_time_limit=phrase_time_limit)
            try:
                text = recognizer.recognize_google(audio)
                callback(text)
            except sr.UnknownValueError:
                callback(None)
            except sr.RequestError as e:
                if show_errors:
                    callback(f"__ERROR__REQUEST__:{e}")
                else:
                    callback(None)
        except Exception as e:
            if show_errors:
                callback(f"__ERROR__MIC__:{e}")
            else:
                callback(None)
    t = threading.Thread(target=worker, daemon=True)
    t.start()

# ------------------ Continuous voice command manager ------------------
class VoiceCommandManager:
    def __init__(self, execute_fn, ui_after_fn):
        """
        execute_fn(text) will be called on each recognized phrase
        ui_after_fn(func) -> schedules func to run on main thread (like root.after)
        """
        self.execute_fn = execute_fn
        self.ui_after = ui_after_fn
        self.listening = False
        self._lock = threading.Lock()

    def start(self):
        with self._lock:
            if self.listening:
                return
            self.listening = True
        self._listen_loop()

    def stop(self):
        with self._lock:
            self.listening = False

    def _listen_loop(self):
        with self._lock:
            if not self.listening:
                return
        # listen once, schedule next listen after callback finishes
        def cb(result):
            # result may be None or string
            try:
                if isinstance(result, str) and result.startswith("__ERROR__"):
                    # show microphone error in UI briefly
                    def show_err():
                        self.ui_after(lambda: messagebox.showwarning("Voice error", result))
                    show_err()
                elif result is not None:
                    # dispatch to execute function on main thread
                    self.ui_after(lambda: self.execute_fn(result))
            except Exception as e:
                # ignore errors in callback
                pass
            # queue next listen if still running
            with self._lock:
                if self.listening:
                    # small delay to avoid tight loop
                    threading.Timer(0.5, self._listen_loop).start()
        recognize_once(cb, timeout=5, phrase_time_limit=6)

# --------------------- LOGIN WINDOW ---------------------
def login_window():
    login = tk.Tk()
    login.title("Login")
    login.geometry("320x220")
    login.resizable(False, False)

    tk.Label(login, text="Username").pack(pady=(12, 2))
    username = tk.Entry(login)
    username.pack(padx=20)

    tk.Label(login, text="Password").pack(pady=(8, 2))
    password = tk.Entry(login, show="*")
    password.pack(padx=20)

    def check_login():
        u = username.get().strip()
        p = password.get().strip()
        if not u or not p:
            messagebox.showerror("Error", "Enter username and password.")
            return

        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT * FROM users WHERE username=? AND password=?", (u, p))
        user = cur.fetchone()
        conn.close()

        if user:
            login.destroy()
            main_app()
        else:
            messagebox.showerror("Error", "Invalid Username or Password")

    tk.Button(login, text="Login", width=12, command=check_login).pack(pady=16)
    tk.Label(login, text="(Default admin / 1234)").pack(pady=(6, 4))

    login.mainloop()


# --------------------- MAIN APP ---------------------
def main_app():
    root = tk.Tk()
    root.title("Smart Expense Tracker")
    root.geometry("900x700")

    # Title
    tk.Label(root, text="Smart Expense Tracker", font=("Arial", 18, "bold")).pack(pady=8)

    # Form
    form_frame = tk.Frame(root)
    form_frame.pack(fill=tk.X, padx=12, pady=6)

    tk.Label(form_frame, text="Amount").grid(row=0, column=0, sticky="w")
    amount_entry = tk.Entry(form_frame)
    amount_entry.grid(row=0, column=1, padx=(6, 2), pady=4)

    # mic button for amount
    amt_mic_btn = tk.Button(form_frame, text="🎤", width=3)
    amt_mic_btn.grid(row=0, column=2, padx=(2, 6))

    tk.Label(form_frame, text="Category").grid(row=1, column=0, sticky="w")
    category_entry = tk.Entry(form_frame)
    category_entry.grid(row=1, column=1, padx=(6, 2), pady=4)

    cat_mic_btn = tk.Button(form_frame, text="🎤", width=3)
    cat_mic_btn.grid(row=1, column=2, padx=(2, 6))

    tk.Label(form_frame, text="Description").grid(row=2, column=0, sticky="w")
    desc_entry = tk.Entry(form_frame, width=60)
    desc_entry.grid(row=2, column=1, columnspan=2, padx=6, pady=4, sticky="w")

    desc_mic_btn = tk.Button(form_frame, text="🎤", width=3)
    desc_mic_btn.grid(row=2, column=3, padx=(2, 6))

    # Voice mode toggle (continuous commands)
    voice_frame = tk.Frame(root)
    voice_frame.pack(fill=tk.X, padx=12, pady=(0,6))

    vcm_label = tk.Label(voice_frame, text="Voice Commands: Stopped", fg="red")
    vcm_label.pack(side=tk.LEFT, padx=6)

    # Buttons - Add, Pie, Edit, Delete, Set Budget
    btn_frame = tk.Frame(root)
    btn_frame.pack(fill=tk.X, padx=12, pady=6)

    add_btn = tk.Button(btn_frame, text="Add Expense", width=14, command=lambda: add_expense())
    add_btn.pack(side=tk.LEFT, padx=6)
    tk.Button(btn_frame, text="Show Pie Chart", width=14, command=lambda: show_pie_chart()).pack(side=tk.LEFT, padx=6)
    tk.Button(btn_frame, text="Edit Selected", width=14, command=lambda: edit_selected()).pack(side=tk.LEFT, padx=6)
    tk.Button(btn_frame, text="Delete Selected", width=14, command=lambda: delete_selected()).pack(side=tk.LEFT, padx=6)
    tk.Button(btn_frame, text="Set Monthly Budget", width=16, command=lambda: set_budget_window(root)).pack(side=tk.LEFT, padx=6)

    # Start/Stop voice commands toggle
    vcm = {'manager': None, 'running': False}
    def ui_after(func):
        root.after(1, func)

    def toggle_voice_commands():
        if not vcm['running']:
            # start
            vcm['manager'] = VoiceCommandManager(execute_voice_command, ui_after)
            vcm['manager'].start()
            vcm['running'] = True
            vcm_label.config(text="Voice Commands: Running", fg="green")
            toggle_btn.config(text="Stop Voice Commands")
        else:
            vcm['manager'].stop()
            vcm['running'] = False
            vcm_label.config(text="Voice Commands: Stopped", fg="red")
            toggle_btn.config(text="Start Voice Commands")

    toggle_btn = tk.Button(voice_frame, text="Start Voice Commands", command=toggle_voice_commands)
    toggle_btn.pack(side=tk.LEFT, padx=8)

    # Budget status
    budget_label = tk.Label(root, text="Budget: Not set for current month", font=("Arial", 11))
    budget_label.pack(pady=6)

    # Table
    table_frame = tk.Frame(root)
    table_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

    columns = ("id", "date", "amount", "category", "description")
    tree = ttk.Treeview(table_frame, columns=columns, show="headings")
    tree.heading("id", text="ID")
    tree.column("id", width=50, anchor="center")
    tree.heading("date", text="Date")
    tree.column("date", width=110, anchor="center")
    tree.heading("amount", text="Amount")
    tree.column("amount", width=100, anchor="center")
    tree.heading("category", text="Category")
    tree.column("category", width=150, anchor="center")
    tree.heading("description", text="Description")
    tree.column("description", width=300, anchor="w")
    tree.pack(fill=tk.BOTH, expand=True, side=tk.LEFT)

    scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=tree.yview)
    tree.configure(yscroll=scrollbar.set)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    # -------------------- FUNCTIONS --------------------
    def load_table():
        for r in tree.get_children():
            tree.delete(r)
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT id, date, amount, category, description FROM expenses ORDER BY id DESC")
        rows = cur.fetchall()
        conn.close()
        for row in rows:
            rlist = list(row)
            if rlist[1] is None:
                rlist[1] = ""
            tree.insert("", tk.END, values=rlist)

    def add_expense(amt_override=None, cat_override=None, desc_override=None, date_override=None):
        amt = amt_override if amt_override is not None else amount_entry.get().strip()
        cat = cat_override if cat_override is not None else category_entry.get().strip()
        desc = desc_override if desc_override is not None else desc_entry.get().strip()
        if not amt or not cat:
            messagebox.showerror("Error", "Amount and Category are required!")
            return
        try:
            amt_f = float(amt)
        except ValueError:
            messagebox.showerror("Error", "Amount must be a number.")
            return

        today = date_override if date_override is not None else datetime.now().strftime("%Y-%m-%d")
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("INSERT INTO expenses (amount, category, description, date) VALUES (?, ?, ?, ?)",
                    (amt_f, cat, desc, today))
        conn.commit()
        conn.close()

        if amt_override is None:
            amount_entry.delete(0, tk.END)
            category_entry.delete(0, tk.END)
            desc_entry.delete(0, tk.END)

        messagebox.showinfo("Success", "Expense Added!")
        load_table()
        update_budget_status(budget_label)

    def delete_selected():
        sel = tree.selection()
        if not sel:
            messagebox.showerror("Error", "Select a record to delete.")
            return
        item = tree.item(sel[0])
        exp_id = item["values"][0]
        # Open confirmation window with voice prompt
        confirm_win = tk.Toplevel(root)
        confirm_win.title("Confirm Delete")
        confirm_win.geometry("420x160")

        tk.Label(confirm_win, text="Are you sure you want to delete this expense?").pack(pady=(12, 6))
        # show details
        tk.Label(confirm_win, text=f"Expense: {item['values'][2]} - {item['values'][3]} - {item['values'][1]}").pack(pady=(0, 8))

        status_label = tk.Label(confirm_win, text="Listening for 'yes' or 'no'... (or click a button)")
        status_label.pack(pady=(4, 8))

        def do_delete():
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("DELETE FROM expenses WHERE id=?", (exp_id,))
            conn.commit()
            conn.close()
            messagebox.showinfo("Deleted", "Expense deleted.")
            confirm_win.destroy()
            load_table()
            update_budget_status(budget_label)

        def do_cancel():
            confirm_win.destroy()

        def voice_callback(result):
            # callback runs in background thread; use after to update UI
            def handle():
                if result is None:
                    status_label.config(text="Couldn't understand voice. Use buttons.")
                    return
                if isinstance(result, str) and result.startswith("__ERROR__"):
                    status_label.config(text=f"Microphone error: {result}")
                    return
                txt = result.lower()
                if ("yes" in txt) or ("delete" in txt) or ("confirm" in txt) or ("हाँ" in txt) or ("हो" in txt) or ("होय" in txt):
                    status_label.config(text=f"Voice: {result} -> Deleting...")
                    do_delete()
                elif ("no" in txt) or ("cancel" in txt) or ("नहीं" in txt) or ("नाही" in txt):
                    status_label.config(text=f"Voice: {result} -> Canceled")
                    do_cancel()
                else:
                    status_label.config(text=f"Voice heard: {result}. Say 'yes' or 'no' or press button.")
            confirm_win.after(1, handle)

        recognize_once(voice_callback, timeout=5, phrase_time_limit=4)

        # Buttons as fallback
        btns = tk.Frame(confirm_win)
        btns.pack(pady=6)
        tk.Button(btns, text="Yes (Delete)", width=14, command=do_delete).pack(side=tk.LEFT, padx=6)
        tk.Button(btns, text="No (Cancel)", width=14, command=do_cancel).pack(side=tk.LEFT, padx=6)

    def edit_selected():
        sel = tree.selection()
        if not sel:
            messagebox.showerror("Error", "Select a record to edit.")
            return
        item = tree.item(sel[0])
        exp_id, date, amount, cat, desc = item["values"]
        open_edit_window(exp_id, date, amount, cat, desc)

    def open_edit_window(exp_id, date, amount, cat, desc):
        edit_win = tk.Toplevel(root)
        edit_win.title("Edit Expense")
        edit_win.geometry("420x380")

        tk.Label(edit_win, text=f"Editing ID: {exp_id}", font=("Arial", 10, "bold")).pack(pady=(6,2))

        tk.Label(edit_win, text="Amount").pack(pady=(6, 0))
        amt_e = tk.Entry(edit_win)
        amt_e.pack(padx=12)
        amt_e.insert(0, amount)

        amt_status = tk.Label(edit_win, text="")
        amt_status.pack()

        amt_mic = tk.Button(edit_win, text="🎤 Record Amount", width=20)
        amt_mic.pack(pady=(4, 8))

        tk.Label(edit_win, text="Category").pack(pady=(4, 0))
        cat_e = tk.Entry(edit_win)
        cat_e.pack(padx=12)
        cat_e.insert(0, cat)

        cat_status = tk.Label(edit_win, text="")
        cat_status.pack()

        cat_mic = tk.Button(edit_win, text="🎤 Record Category", width=20)
        cat_mic.pack(pady=(4, 8))

        tk.Label(edit_win, text="Description").pack(pady=(4, 0))
        desc_e = tk.Entry(edit_win, width=50)
        desc_e.pack(padx=12)
        desc_e.insert(0, desc)

        desc_status = tk.Label(edit_win, text="")
        desc_status.pack()

        desc_mic = tk.Button(edit_win, text="🎤 Record Description", width=20)
        desc_mic.pack(pady=(4, 8))

        tk.Label(edit_win, text="Date (YYYY-MM-DD) - optional").pack(pady=(8, 0))
        date_e = tk.Entry(edit_win)
        date_e.pack(padx=12)
        date_e.insert(0, date if date else "")

        # attach voice handlers
        def make_voice_field(btn, status_label, entry_widget, hint):
            def cb(result):
                def ui_update():
                    btn.config(state=tk.NORMAL, text="🎤 Record " + ("Amount" if hint=="amount" else "Field"))
                    if result is None:
                        status_label.config(text="Couldn't understand voice.")
                        return
                    if isinstance(result, str) and result.startswith("__ERROR__"):
                        status_label.config(text=f"Mic error: {result}")
                        return
                    status_label.config(text=f"Voice: {result}")
                    txt = result.strip()
                    if hint == "amount":
                        m = re.search(r"[\d]+(?:\.\d+)?", txt.replace(',', ''))
                        if m:
                            entry_widget.delete(0, tk.END)
                            entry_widget.insert(0, m.group())
                        else:
                            # leave text so user can edit
                            entry_widget.delete(0, tk.END)
                            entry_widget.insert(0, txt)
                    else:
                        entry_widget.delete(0, tk.END)
                        entry_widget.insert(0, txt)
                edit_win.after(1, ui_update)
            def on_click():
                btn.config(state=tk.DISABLED, text="Listening...")
                recognize_once(cb, timeout=6, phrase_time_limit=6)
            btn.config(command=on_click)
        make_voice_field(amt_mic, amt_status, amt_e, "amount")
        make_voice_field(cat_mic, cat_status, cat_e, "text")
        make_voice_field(desc_mic, desc_status, desc_e, "text")

        def save_changes():
            new_amt = amt_e.get().strip()
            new_cat = cat_e.get().strip()
            new_desc = desc_e.get().strip()
            new_date = date_e.get().strip()

            if not new_amt or not new_cat:
                messagebox.showerror("Error", "Amount and Category required.")
                return
            try:
                new_amt_f = float(new_amt)
            except ValueError:
                messagebox.showerror("Error", "Amount must be numeric.")
                return

            if new_date:
                try:
                    datetime.strptime(new_date, "%Y-%m-%d")
                except ValueError:
                    messagebox.showerror("Error", "Date must be YYYY-MM-DD.")
                    return
            else:
                new_date = date

            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("""
                UPDATE expenses
                SET amount=?, category=?, description=?, date=?
                WHERE id=?
            """, (new_amt_f, new_cat, new_desc, new_date, exp_id))
            conn.commit()
            conn.close()

            messagebox.showinfo("Updated", "Expense updated.")
            edit_win.destroy()
            load_table()
            update_budget_status(budget_label)

        tk.Button(edit_win, text="Save", command=save_changes).pack(pady=12)

    def show_pie_chart():
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT category, SUM(amount) FROM expenses WHERE date IS NOT NULL AND date != '' GROUP BY category")
        data = cur.fetchall()
        conn.close()

        if not data:
            messagebox.showerror("Error", "No data to display!")
            return

        categories = [d[0] for d in data]
        amounts = [d[1] for d in data]

        # Create pie-chart window
        pie_win = tk.Toplevel(root)
        pie_win.title("Expense Distribution (Pie Chart)")
        pie_win.geometry("550x520")

        fig = plt.Figure(figsize=(5, 5), dpi=100)
        ax = fig.add_subplot(111)
        ax.pie(amounts, labels=categories, autopct='%1.1f%%')
        ax.set_title("Expense Distribution")

        canvas = FigureCanvasTkAgg(fig, master=pie_win)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    # ------------------ Budget feature ------------------
    def set_budget_window(parent):
        win = tk.Toplevel(parent)
        win.title("Set Monthly Budget")
        win.geometry("320x160")
        win.resizable(False, False)

        tk.Label(win, text="Enter monthly budget (₹):").pack(pady=(12, 6))
        budget_entry = tk.Entry(win)
        budget_entry.pack(padx=20)

        month_key = datetime.now().strftime("%Y-%m")
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT amount FROM budget WHERE month=?", (month_key,))
        existing = cur.fetchone()
        conn.close()
        if existing:
            budget_entry.insert(0, str(existing[0]))

        def save_budget():
            val = budget_entry.get().strip()
            if not val:
                messagebox.showerror("Error", "Enter a numeric budget value.")
                return
            try:
                val_f = float(val)
            except ValueError:
                messagebox.showerror("Error", "Budget must be a number.")
                return
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("INSERT OR REPLACE INTO budget (month, amount) VALUES (?, ?)", (month_key, val_f))
            conn.commit()
            conn.close()
            messagebox.showinfo("Success", "Budget saved.")
            win.destroy()
            update_budget_status(budget_label)

        tk.Button(win, text="Save Budget", command=save_budget).pack(pady=12)

    def update_budget_status(label_widget):
        month_key = datetime.now().strftime("%Y-%m")
        conn = sqlite3.connect(DB_FILE)
        cur = conn.cursor()
        cur.execute("SELECT amount FROM budget WHERE month=?", (month_key,))
        row = cur.fetchone()

        # Sum expenses for the month: match date starting with 'YYYY-MM'
        cur.execute("SELECT SUM(amount) FROM expenses WHERE date LIKE ?", (month_key + '%',))
        spent_row = cur.fetchone()
        conn.close()

        spent = spent_row[0] if spent_row and spent_row[0] is not None else 0.0

        if not row:
            label_widget.config(text="Budget: Not set for current month", fg="black")
            return

        budget = row[0] or 0.0
        percent = (spent / budget * 100) if budget > 0 else 0.0
        text = f"Budget: ₹{budget:.2f} | Spent: ₹{spent:.2f} ({percent:.1f}%)"

        # color and warnings
        if percent >= 100:
            label_widget.config(text=text, fg="red")
            messagebox.showwarning("Budget Exceeded", "❌ You have exceeded this month's budget!")
        elif percent >= 80:
            label_widget.config(text=text, fg="orange")
            messagebox.showwarning("Budget Warning", "⚠ You have used 80% or more of your monthly budget.")
        else:
            label_widget.config(text=text, fg="green")

    # ----- Wire mic buttons for Add form -----
    def wire_add_mic_buttons():
        def fill_entry_from_voice(btn, entry_widget, hint):
            def callback(result):
                def ui_update():
                    btn.config(state=tk.NORMAL, text="🎤")
                    if result is None:
                        messagebox.showinfo("Voice", "Could not understand voice input.")
                        return
                    if isinstance(result, str) and result.startswith("__ERROR__"):
                        messagebox.showerror("Voice error", result)
                        return
                    txt = result.strip()
                    if hint == "amount":
                        m = re.search(r"[\d]+(?:\.\d+)?", txt.replace(',', ''))
                        if m:
                            entry_widget.delete(0, tk.END)
                            entry_widget.insert(0, m.group())
                        else:
                            entry_widget.delete(0, tk.END)
                            entry_widget.insert(0, txt)
                    else:
                        entry_widget.delete(0, tk.END)
                        entry_widget.insert(0, txt)
                root.after(1, ui_update)
            def on_click():
                btn.config(state=tk.DISABLED, text="Listening...")
                recognize_once(callback, timeout=6, phrase_time_limit=6)
            btn.config(command=on_click)
        fill_entry_from_voice(amt_mic_btn, amount_entry, "amount")
        fill_entry_from_voice(cat_mic_btn, category_entry, "text")
        fill_entry_from_voice(desc_mic_btn, desc_entry, "text")
    wire_add_mic_buttons()

    # -------------------- VOICE COMMAND PARSING --------------------
    # categories common words for quick detection
    COMMON_CATEGORIES = ["food", "travel", "transport", "grocery", "groceries", "shopping", "rent", "bills", "salary", "entertainment", "taxi", "dinner", "lunch", "breakfast", "medicine"]

    def extract_first_number(text):
        # find first numeric token (digits)
        m = re.search(r"[\d]+(?:\.\d+)?", text.replace(',', ''))
        if m:
            return m.group()
        return None

    def find_category_in_text(text):
        # look for common categories in text (english)
        t = text.lower()
        for c in COMMON_CATEGORIES:
            if c in t:
                return c
        # try some Hindi/Marathi words mapping (basic)
        hindi_map = {
            "खाना":"food", "भोजन":"food", "खाणे":"food", "भोजनासाठी":"food",
            "या":"misc"
        }
        for hk, en in hindi_map.items():
            if hk in t:
                return en
        return None

    def parse_add_command(text):
        """
        Try to parse: amount, category, description from text.
        Returns (amount_str or None, category or None, description or None)
        """
        t = text.lower()
        amount = extract_first_number(t)

        category = find_category_in_text(t)
        # if category still None, try to find 'in <category>' or 'for <category>'
        m = re.search(r"(?:for|in|के लिए|साठी|मध्ये)\s+([a-zA-Z\u0900-\u097f0-9\-]+)", text, flags=re.IGNORECASE)
        if m and not category:
            cat_candidate = m.group(1).strip()
            category = cat_candidate

        # make description: remove amount and category words
        desc = text
        if amount:
            desc = re.sub(re.escape(amount), "", desc, count=1)
        if category:
            desc = desc.replace(category, "")
        # cleanup
        desc = re.sub(r"\b(add|added|jodo|जोड़ा|जोड़ो|जोडा|जोडा)\b", "", desc, flags=re.IGNORECASE)
        desc = desc.strip()
        if desc == "":
            desc = None
        return (amount, category, desc)

    def parse_edit_command(text):
        """
        Examples:
          'edit expense 5'
          'edit expense number 7'
          Hindi/Marathi: 'पांच नंबर खर्च एडिट करो' (we look for number)
        Returns id (int) or None
        """
        t = text.lower()
        # try "expense 5" or "expense number 5"
        m = re.search(r"expense(?:\s+number)?\s+(\d+)", t)
        if m:
            return int(m.group(1))
        # try plain 'edit 5' or 'edit number 5'
        m2 = re.search(r"edit(?:\s+number)?\s+(\d+)", t)
        if m2:
            return int(m2.group(1))
        # try Hindi/Marathi keywords for number: 'नंबर 5' or 'नंबर पाच' - only digits handled
        m3 = re.search(r"नंबर\s+(\d+)", t)
        if m3:
            return int(m3.group(1))
        m4 = re.search(r"(\d+)\s+नंबर", t)
        if m4:
            return int(m4.group(1))
        # generic first number
        num = extract_first_number(t)
        if num:
            # if command contains edit-like words, assume this is ID
            if any(k in t for k in ["edit", "एडिट", "संपादित", "सुधार", "editar", "सुधारा"]):
                return int(float(num))
        return None

    def parse_delete_command(text):
        # similar to edit
        return parse_edit_command(text)

    def execute_voice_command(text):
        """
        Main dispatcher for continuous voice commands.
        This runs on the main thread via ui_after scheduling.
        """
        txt = text.strip()
        low = txt.lower()
        # show toast
        try:
            messagebox.showinfo("Voice Command", f"Recognized: {txt}")
        except:
            pass

        # 1) Add command detection
        if any(k in low for k in ["add ", "add,", "addexpense", "add expense", "जोड़", "जोड", "जोडा", "जोड़ो", "जोडा", "जोडा", "जोडा", "जोडा", "जोडू"]):
            amt, cat, desc = parse_add_command(txt)
            if amt is None or cat is None:
                # open add dialog prefilled so user can type missing pieces
                try:
                    pre_amt = amt if amt else ""
                    pre_cat = cat if cat else ""
                    pre_desc = desc if desc else ""
                    open_add_prefill(pre_amt, pre_cat, pre_desc)
                except Exception as e:
                    messagebox.showerror("Add Failed", f"Couldn't prefill add: {e}")
                return
            # insert
            try:
                add_expense(amt_override=amt, cat_override=(cat or "Misc"), desc_override=(desc or ""))
                return
            except Exception as e:
                messagebox.showerror("Add failed", f"Error adding expense: {e}")
                return

        # 2) Edit command detection
        if any(k in low for k in ["edit", "एडिट", "संपादित", "सुधार", "सुधारा", "editar", "बदल"]):
            eid = parse_edit_command(txt)
            if eid is None:
                messagebox.showinfo("Edit", "Couldn't find expense id in your command. Say 'edit expense 5'.")
                return
            # fetch the expense
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT id, date, amount, category, description FROM expenses WHERE id=?", (eid,))
            row = cur.fetchone()
            conn.close()
            if not row:
                messagebox.showerror("Edit", f"No expense with id {eid}")
                return
            # open edit dialog for this id
            open_edit_window(row[0], row[1], row[2], row[3], row[4])
            return

        # 3) Delete command detection
        if any(k in low for k in ["delete", "डिलीट", "हटाओ", "हटवा", "काढा", "delete expense", "delete record", "डिलिट"]):
            eid = parse_delete_command(txt)
            if eid is None:
                messagebox.showinfo("Delete", "Couldn't find expense id in your command. Say 'delete expense 10'.")
                return
            # find and delete via confirm dialog
            conn = sqlite3.connect(DB_FILE)
            cur = conn.cursor()
            cur.execute("SELECT id, date, amount, category, description FROM expenses WHERE id=?", (eid,))
            row = cur.fetchone()
            conn.close()
            if not row:
                messagebox.showerror("Delete", f"No expense with id {eid}")
                return
            # select the row in tree (if present)
            # open confirm dialog like delete_selected but for ID
            def confirm_and_delete_for_id():
                confirm_win = tk.Toplevel(root)
                confirm_win.title("Confirm Delete")
                confirm_win.geometry("420x160")
                tk.Label(confirm_win, text="Are you sure you want to delete this expense?").pack(pady=(12, 6))
                tk.Label(confirm_win, text=f"Expense: {row[2]} - {row[3]} - {row[1]}").pack(pady=(0, 8))
                status_label = tk.Label(confirm_win, text="Listening for 'yes' or 'no'... (or click a button)")
                status_label.pack(pady=(4, 8))

                def do_delete():
                    conn2 = sqlite3.connect(DB_FILE)
                    cur2 = conn2.cursor()
                    cur2.execute("DELETE FROM expenses WHERE id=?", (eid,))
                    conn2.commit()
                    conn2.close()
                    messagebox.showinfo("Deleted", "Expense deleted.")
                    confirm_win.destroy()
                    load_table()
                    update_budget_status(budget_label)

                def do_cancel():
                    confirm_win.destroy()

                def voice_callback(result):
                    def handle():
                        if result is None:
                            status_label.config(text="Couldn't understand voice. Use buttons.")
                            return
                        if isinstance(result, str) and result.startswith("__ERROR__"):
                            status_label.config(text=f"Microphone error: {result}")
                            return
                        txt2 = result.lower()
                        if ("yes" in txt2) or ("delete" in txt2) or ("confirm" in txt2) or ("हाँ" in txt2) or ("हो" in txt2) or ("होय" in txt2):
                            status_label.config(text=f"Voice: {result} -> Deleting...")
                            do_delete()
                        elif ("no" in txt2) or ("cancel" in txt2) or ("नहीं" in txt2) or ("नाही" in txt2):
                            status_label.config(text=f"Voice: {result} -> Canceled")
                            do_cancel()
                        else:
                            status_label.config(text=f"Voice heard: {result}. Say 'yes' or 'no' or press button.")
                    confirm_win.after(1, handle)
                recognize_once(voice_callback, timeout=5, phrase_time_limit=4)
                btns = tk.Frame(confirm_win)
                btns.pack(pady=6)
                tk.Button(btns, text="Yes (Delete)", width=14, command=do_delete).pack(side=tk.LEFT, padx=6)
                tk.Button(btns, text="No (Cancel)", width=14, command=do_cancel).pack(side=tk.LEFT, padx=6)
            confirm_and_delete_for_id()
            return

        # 4) Other / unrecognized commands -> show help
        messagebox.showinfo("Voice command", "Command not recognized. Try:\n"
                             "- Add: 'add 200 food lunch' (English) or 'दो सौ रुपये फूड में जोड़ो' (Hindi)\n"
                             "- Edit: 'edit expense 5'\n"
                             "- Delete: 'delete expense 10'")

    def open_add_prefill(pre_amt, pre_cat, pre_desc):
        """
        Open a small dialog that allows user to edit parsed fields and confirm add.
        This is used when voice add parsing was incomplete.
        """
        add_win = tk.Toplevel(root)
        add_win.title("Confirm Add (voice prefill)")
        add_win.geometry("420x260")

        tk.Label(add_win, text="Amount").pack(pady=(8,0))
        amt_w = tk.Entry(add_win); amt_w.pack(padx=12); amt_w.insert(0, pre_amt)

        tk.Label(add_win, text="Category").pack(pady=(8,0))
        cat_w = tk.Entry(add_win); cat_w.pack(padx=12); cat_w.insert(0, pre_cat)

        tk.Label(add_win, text="Description").pack(pady=(8,0))
        desc_w = tk.Entry(add_win, width=50); desc_w.pack(padx=12); desc_w.insert(0, pre_desc)

        status = tk.Label(add_win, text="If values look correct, click Save. Or re-record fields.")
        status.pack(pady=(6,4))

        # allow recording each field within this confirm window
        def wire_local_record(btn, entry_widget, hint):
            def callback(result):
                def ui_update():
                    btn.config(state=tk.NORMAL, text="🎤")
                    if result is None:
                        messagebox.showinfo("Voice", "Could not understand voice input.")
                        return
                    txt = result.strip()
                    if hint == "amount":
                        m = re.search(r"[\d]+(?:\.\d+)?", txt.replace(',', ''))
                        if m:
                            entry_widget.delete(0, tk.END); entry_widget.insert(0, m.group())
                        else:
                            entry_widget.delete(0, tk.END); entry_widget.insert(0, txt)
                    else:
                        entry_widget.delete(0, tk.END); entry_widget.insert(0, txt)
                add_win.after(1, ui_update)
            def on_click():
                btn.config(state=tk.DISABLED, text="Listening...")
                recognize_once(callback, timeout=6, phrase_time_limit=6)
            btn.config(command=on_click)

        amt_rec = tk.Button(add_win, text="🎤", width=3)
        amt_rec.pack()
        wire_local_record(amt_rec, amt_w, "amount")

        def save_and_close():
            a = amt_w.get().strip(); c = cat_w.get().strip(); d = desc_w.get().strip()
            if not a or not c:
                messagebox.showerror("Error", "Amount and Category required.")
                return
            try:
                float(a)
            except:
                messagebox.showerror("Error", "Amount must be numeric.")
                return
            add_expense(amt_override=a, cat_override=c, desc_override=d)
            add_win.destroy()

        tk.Button(add_win, text="Save", command=save_and_close).pack(pady=8)

    # initial load
    load_table()
    update_budget_status(budget_label)

    root.mainloop()

# --------------------- START APP ---------------------
if __name__ == "__main__":
    init_db()
    login_window()
