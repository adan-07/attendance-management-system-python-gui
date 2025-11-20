# attendance_app.py
# Python 3.8+
import sqlite3
import datetime
import os
from tkinter import *
from tkinter import ttk, messagebox, simpledialog, filedialog
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet

DB_FILE = "attendance.db"

# ---------- Database helper ----------
class DB:
    def __init__(self, dbfile=DB_FILE):
        self.conn = sqlite3.connect(dbfile)
        self.cur = self.conn.cursor()
        self._create_tables()

    def _create_tables(self):
        self.cur.execute('''
            CREATE TABLE IF NOT EXISTS students(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roll_no TEXT UNIQUE NOT NULL,
                name TEXT
            )
        ''')
        self.cur.execute('''
            CREATE TABLE IF NOT EXISTS attendance(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roll_no TEXT,
                date TEXT,
                status TEXT,
                UNIQUE(roll_no,date)
            )
        ''')
        self.conn.commit()

    # Student ops
    def add_student(self, roll_no, name):
        try:
            self.cur.execute("INSERT INTO students(roll_no,name) VALUES(?,?)", (roll_no, name))
            self.conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def update_student(self, roll_no, name):
        self.cur.execute("UPDATE students SET name=? WHERE roll_no=?", (name, roll_no))
        self.conn.commit()

    def delete_student(self, roll_no):
        self.cur.execute("DELETE FROM students WHERE roll_no=?", (roll_no,))
        self.cur.execute("DELETE FROM attendance WHERE roll_no=?", (roll_no,))
        self.conn.commit()

    def get_all_students(self, order_by="roll_no"):
        self.cur.execute(f"SELECT roll_no,name FROM students ORDER BY {order_by}")
        return self.cur.fetchall()

    def get_student(self, roll_no):
        self.cur.execute("SELECT roll_no,name FROM students WHERE roll_no=?", (roll_no,))
        return self.cur.fetchone()

    # Attendance ops
    def set_attendance(self, roll_no, date_str, status):
        # insert or replace
        self.cur.execute('''
            INSERT INTO attendance(roll_no,date,status) VALUES(?,?,?)
            ON CONFLICT(roll_no,date) DO UPDATE SET status=excluded.status
        ''', (roll_no, date_str, status))
        self.conn.commit()

    def bulk_set_attendance(self, date_str, status):
        students = self.get_all_students()
        for r, _ in students:
            self.set_attendance(r, date_str, status)

    def get_attendance_for_date(self, date_str):
        self.cur.execute("SELECT roll_no,status FROM attendance WHERE date=?", (date_str,))
        return dict(self.cur.fetchall())

    def get_month_attendance(self, year, month):
        # returns {roll_no: {date: status}}
        start = datetime.date(year, month, 1)
        if month == 12:
            end = datetime.date(year+1, 1, 1)
        else:
            end = datetime.date(year, month+1, 1)
        self.cur.execute("SELECT roll_no,date,status FROM attendance WHERE date >= ? AND date < ?", (start.isoformat(), end.isoformat()))
        rows = self.cur.fetchall()
        data = {}
        for r, d, s in rows:
            data.setdefault(r, {})[d] = s
        return data

    def close(self):
        self.conn.close()

# ---------- Utility ----------
def is_weekend(date_obj):
    # 5 = Saturday, 6 = Sunday (weekday(): Mon=0)
    return date_obj.weekday() in (5,6)

def ensure_roll_format(roll):
    # enforce pattern like 241101 (6 digits) - adjust rule as needed
    return roll.isdigit() and len(roll) == 6

# ---------- GUI App ----------
class AttendanceApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Attendance Management System — Adan Edition")
        self.root.geometry("980x680")
        self.root.minsize(900, 600)
        self.db = DB()
        self.style = ttk.Style()
        self._setup_style()
        self._build_ui()
        self.refresh_student_list()

    def _setup_style(self):
        # Fancy-ish theme using ttk
        self.style.theme_use('clam')
        self.style.configure("TFrame", background="#f6f8ff")
        self.style.configure("Header.TLabel", font=("Helvetica", 18, "bold"), background="#3a6df0", foreground="white", padding=10)
        self.style.configure("TButton", font=("Helvetica", 10, "bold"), padding=6)
        self.style.map("TButton", foreground=[('!disabled','white')], background=[('!disabled','#5b8cff')])
        self.style.configure("Accent.TButton", background="#ff7ab6", foreground="white", font=("Helvetica",10,"bold"))
        self.style.configure("Treeview", font=("Helvetica", 11), rowheight=28)
        self.style.configure("TEntry", padding=6)

    def _build_ui(self):
        # Header
        header = ttk.Frame(self.root)
        header.pack(fill=X)
        ttk.Label(header, text="Attendance Management System", style="Header.TLabel").pack(fill=X)

        # Main frames
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill=BOTH, expand=True)

        left = ttk.Frame(main)
        left.pack(side=LEFT, fill=Y, padx=(0,8))

        right = ttk.Frame(main)
        right.pack(side=RIGHT, fill=BOTH, expand=True)

        # --- Left: Student management ---
        sframe = ttk.LabelFrame(left, text="Students", padding=8)
        sframe.pack(fill=Y, expand=True)

        self.search_var = StringVar()
        search_entry = ttk.Entry(sframe, textvariable=self.search_var)
        search_entry.pack(fill=X, padx=6, pady=6)
        search_entry.bind("<KeyRelease>", lambda e: self.refresh_student_list())

        btns = ttk.Frame(sframe)
        btns.pack(fill=X, padx=6, pady=4)
        ttk.Button(btns, text="Add Student", command=self.add_student_dialog).pack(side=LEFT, fill=X, expand=True, padx=2)
        ttk.Button(btns, text="Edit Selected", command=self.edit_selected).pack(side=LEFT, fill=X, expand=True, padx=2)
        ttk.Button(btns, text="Delete Selected", command=self.delete_selected).pack(side=LEFT, fill=X, expand=True, padx=2)

        bulk = ttk.Frame(sframe)
        bulk.pack(fill=X, padx=6, pady=4)
        ttk.Button(bulk, text="Bulk Add Rolls 241101..241170", command=self.bulk_generate_rolls).pack(fill=X)

        # Student tree
        self.student_tree = ttk.Treeview(sframe, columns=("roll","name"), show="headings", height=18)
        self.student_tree.heading("roll", text="Roll No")
        self.student_tree.heading("name", text="Name")
        self.student_tree.pack(fill=BOTH, expand=True, padx=6, pady=(4,0))

        # --- Right: Attendance & Reports ---
        top_right = ttk.Frame(right)
        top_right.pack(fill=X)

        datefrm = ttk.Frame(top_right)
        datefrm.pack(side=LEFT, padx=6, pady=6)
        ttk.Label(datefrm, text="Date:").pack(side=LEFT)
        self.date_var = StringVar()
        self.date_var.set(datetime.date.today().isoformat())
        self.date_entry = ttk.Entry(datefrm, textvariable=self.date_var, width=12)
        self.date_entry.pack(side=LEFT, padx=(6,0))
        ttk.Button(datefrm, text="Today", command=self.set_today).pack(side=LEFT, padx=6)

        # Global quick buttons
        quick = ttk.Frame(top_right)
        quick.pack(side=RIGHT, padx=6)
        ttk.Button(quick, text="All Present", style="Accent.TButton", command=lambda: self.bulk_mark("P")).pack(side=LEFT, padx=4)
        ttk.Button(quick, text="All Absent", style="Accent.TButton", command=lambda: self.bulk_mark("A")).pack(side=LEFT, padx=4)
        ttk.Button(quick, text="All Leave", style="Accent.TButton", command=lambda: self.bulk_mark("L")).pack(side=LEFT, padx=4)

        # Attendance list
        att_frame = ttk.LabelFrame(right, text="Attendance Marking", padding=8)
        att_frame.pack(fill=BOTH, expand=True, padx=6, pady=6)

        cols = ("roll","name","status")
        self.att_tree = ttk.Treeview(att_frame, columns=cols, show="headings")
        self.att_tree.heading("roll", text="Roll")
        self.att_tree.heading("name", text="Name")
        self.att_tree.heading("status", text="Status (P/A/L)")
        self.att_tree.column("status", width=100, anchor=CENTER)
        self.att_tree.pack(fill=BOTH, expand=True, side=LEFT)
        self.att_tree.bind("<Double-1>", self.toggle_selected_status)

        scrollbar = ttk.Scrollbar(att_frame, orient=VERTICAL, command=self.att_tree.yview)
        scrollbar.pack(side=LEFT, fill=Y)
        self.att_tree.configure(yscroll=scrollbar.set)

        # Right-side actions
        rside = ttk.Frame(right)
        rside.pack(fill=X, padx=6)
        ttk.Button(rside, text="Load Attendance", command=self.load_attendance_for_date).pack(side=LEFT, padx=4)
        ttk.Button(rside, text="Save Selections", command=self.save_attendance_from_tree).pack(side=LEFT, padx=4)
        ttk.Button(rside, text="Daily Report (PDF)", command=self.export_daily_pdf).pack(side=LEFT, padx=4)
        ttk.Button(rside, text="Monthly Report (PDF)", command=self.export_monthly_pdf).pack(side=LEFT, padx=4)

        # Status bar
        self.status_var = StringVar()
        statusbar = ttk.Label(self.root, textvariable=self.status_var, relief=SUNKEN, anchor=W)
        statusbar.pack(side=BOTTOM, fill=X)
        self.set_status("Ready — Make it fancy, win the competition.")

    # ---------- Student functions ----------
    def refresh_student_list(self):
        query = self.search_var.get().strip().lower()
        for i in self.student_tree.get_children():
            self.student_tree.delete(i)
        for roll, name in self.db.get_all_students():
            if query:
                if query not in roll.lower() and query not in (name or "").lower():
                    continue
            self.student_tree.insert("", "end", values=(roll, name or ""))

        # refresh attendance panel as well
        self.load_attendance_for_date()

    def add_student_dialog(self):
        roll = simpledialog.askstring("Roll No", "Enter roll number (e.g. 241101):", parent=self.root)
        if not roll:
            return
        if not ensure_roll_format(roll):
            messagebox.showerror("Invalid", "Roll number must be 6 digits (e.g. 241101).")
            return
        name = simpledialog.askstring("Name", "Enter student name (optional):", parent=self.root)
        ok = self.db.add_student(roll, name or "")
        if not ok:
            messagebox.showerror("Error", "Roll number already exists.")
        else:
            self.set_status(f"Added student {roll} - {name}")
            self.refresh_student_list()

    def edit_selected(self):
        sel = self.student_tree.selection()
        if not sel:
            messagebox.showinfo("Select", "Select a student to edit.")
            return
        roll, name = self.student_tree.item(sel[0])["values"]
        new_name = simpledialog.askstring("Edit Name", f"Edit name for {roll}:", initialvalue=name, parent=self.root)
        if new_name is None:
            return
        self.db.update_student(roll, new_name)
        self.set_status(f"Updated {roll}")
        self.refresh_student_list()

    def delete_selected(self):
        sel = self.student_tree.selection()
        if not sel:
            messagebox.showinfo("Select", "Select a student to delete.")
            return
        roll = self.student_tree.item(sel[0])["values"][0]
        if messagebox.askyesno("Confirm", f"Delete {roll} and all attendance?"):
            self.db.delete_student(roll)
            self.set_status(f"Deleted {roll}")
            self.refresh_student_list()

    def bulk_generate_rolls(self):
        # Adds 241101..241170 if they don't exist
        start = 241101
        count = 70
        added = 0
        for i in range(count):
            r = str(start + i)
            ok = self.db.add_student(r, f"Student {r}")
            if ok:
                added += 1
        self.set_status(f"Bulk generation complete. Added {added} students (241101..241{100+count}).")
        self.refresh_student_list()

    # ---------- Attendance functions ----------
    def set_today(self):
        self.date_var.set(datetime.date.today().isoformat())
        self.load_attendance_for_date()

    def load_attendance_for_date(self):
        date_str = self.date_var.get().strip()
        try:
            d = datetime.date.fromisoformat(date_str)
        except Exception:
            messagebox.showerror("Date error", "Enter date as YYYY-MM-DD")
            return
        is_wk = is_weekend(d)
        self.att_tree.delete(*self.att_tree.get_children())
        students = self.db.get_all_students()
        existing = self.db.get_attendance_for_date(date_str)
        for roll, name in students:
            status = existing.get(roll, "")
            # if weekend, mark disabled (but still show)
            display_status = status if status else ("" if not is_wk else "SKIP")
            self.att_tree.insert("", "end", values=(roll, name or "", display_status))
        self.set_status(f"Loaded attendance for {date_str}" + (" (Weekend — auto-skip)" if is_wk else ""))

    def toggle_selected_status(self, event=None):
        sel = self.att_tree.selection()
        if not sel:
            return
        item = sel[0]
        roll, name, status = self.att_tree.item(item)["values"]
        # cycle P -> A -> L -> ""
        nxt = "" if status == "L" else ("L" if status == "A" else ("A" if status == "P" else "P"))
        # Prevent toggling if date is weekend
        try:
            d = datetime.date.fromisoformat(self.date_var.get().strip())
            if is_weekend(d):
                messagebox.showinfo("Weekend", "This date is weekend (Sat/Sun). Attendance is usually skipped.")
        except:
            pass
        self.att_tree.item(item, values=(roll, name, nxt))

    def save_attendance_from_tree(self):
        date_str = self.date_var.get().strip()
        try:
            d = datetime.date.fromisoformat(date_str)
        except Exception:
            messagebox.showerror("Date error", "Enter date as YYYY-MM-DD")
            return
        rows = self.att_tree.get_children()
        for r in rows:
            roll, name, status = self.att_tree.item(r)["values"]
            # convert SKIP to blank (don't save) or save as A? we'll not save SKIP
            if status == "SKIP" or status == "":
                # do not write anything (so it can be left blank)
                continue
            if status not in ("P","A","L"):
                continue
            self.db.set_attendance(roll, date_str, status)
        self.set_status(f"Attendance for {date_str} saved.")

    def bulk_mark(self, status):
        date_str = self.date_var.get().strip()
        try:
            d = datetime.date.fromisoformat(date_str)
        except:
            messagebox.showerror("Date error", "Enter date as YYYY-MM-DD")
            return
        if is_weekend(d):
            if not messagebox.askyesno("Weekend", "This date is weekend. Do you still want to mark?"):
                return
        self.db.bulk_set_attendance(date_str, status)
        self.load_attendance_for_date()
        self.set_status(f"All students marked {status} for {date_str}.")

    # ---------- Reports & PDF ----------
    def export_daily_pdf(self):
        date_str = self.date_var.get().strip()
        try:
            d = datetime.date.fromisoformat(date_str)
        except:
            messagebox.showerror("Date error", "Enter date as YYYY-MM-DD")
            return

        students = self.db.get_all_students()
        attendance = self.db.get_attendance_for_date(date_str)

        rows = [["Roll No", "Name", "Status"]]
        present = absent = leave = 0
        absent_list = []
        for roll, name in students:
            st = attendance.get(roll, "")
            if st == "P":
                present += 1
            elif st == "A":
                absent += 1
                absent_list.append(f"{roll} - {name}")
            elif st == "L":
                leave += 1
            else:
                # treat blank as Absent for daily report? We'll count blank as Absent visually.
                absent += 1
                absent_list.append(f"{roll} - {name}")
                st = "A"
            rows.append([roll, name, st])

        summary = [
            ["Date", date_str],
            ["Total Students", len(students)],
            ["Present", present],
            ["Leave (Counted as Present)", leave],
            ["Absent", absent],
        ]

        file = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF","*.pdf")], title="Save daily report as")
        if not file:
            return

        self._build_pdf(file, f"Daily Attendance Report — {date_str}", summary, rows)
        self.set_status(f"Saved daily PDF: {os.path.basename(file)}")

    def export_monthly_pdf(self):
        # Ask for year and month
        ym = simpledialog.askstring("Month", "Enter month as YYYY-MM (e.g. 2025-11):", parent=self.root)
        if not ym:
            return
        try:
            year, month = [int(x) for x in ym.split("-")]
            start = datetime.date(year, month, 1)
        except:
            messagebox.showerror("Format error", "Use YYYY-MM (e.g. 2025-11)")
            return

        students = self.db.get_all_students()
        att = self.db.get_month_attendance(year, month)

        # Compute working days (skip weekends)
        days = []
        cur = start
        if month == 12:
            end = datetime.date(year+1, 1, 1)
        else:
            end = datetime.date(year, month+1, 1)
        while cur < end:
            if not is_weekend(cur):
                days.append(cur)
            cur += datetime.timedelta(days=1)
        working_days = len(days)

        rows = [["Roll No", "Name", "PresentDays (incl Leave)", "WorkingDays", "Percent"]]
        for roll, name in students:
            day_map = att.get(roll, {})
            present_days = 0
            for d in days:
                s = day_map.get(d.isoformat(), "")
                if s == "P" or s == "L":
                    present_days += 1
            percent = (present_days / working_days * 100) if working_days else 0
            rows.append([roll, name, str(present_days), str(working_days), f"{percent:.2f}%"])

        file = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF","*.pdf")], title="Save monthly report as")
        if not file:
            return

        self._build_pdf(file, f"Monthly Attendance Report — {ym}", [], rows)
        self.set_status(f"Saved monthly PDF: {os.path.basename(file)}")

    def _build_pdf(self, filename, title, summary_rows, table_rows):
        doc = SimpleDocTemplate(filename, pagesize=A4, rightMargin=30,leftMargin=30, topMargin=30,bottomMargin=18)
        story = []
        styles = getSampleStyleSheet()
        story.append(Paragraph(title, styles["Title"]))
        story.append(Spacer(1,12))
        if summary_rows:
            for k,v in summary_rows:
                story.append(Paragraph(f"<b>{k}:</b> {v}", styles["Normal"]))
            story.append(Spacer(1,12))

        t = Table(table_rows, repeatRows=1)
        t.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,0),colors.HexColor("#3a6df0")),
            ('TEXTCOLOR',(0,0),(-1,0),colors.white),
            ('ALIGN',(0,0),(-1,-1),'CENTER'),
            ('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),
            ('GRID',(0,0),(-1,-1),0.5,colors.grey),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.whitesmoke, colors.lightgrey])
        ]))
        story.append(t)
        doc.build(story)

    # ---------- Helpers ----------
    def set_status(self, text):
        self.status_var.set(text)

    def on_close(self):
        self.db.close()
        self.root.destroy()

# ---------- Run ----------
if __name__ == "__main__":
    root = Tk()
    app = AttendanceApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
