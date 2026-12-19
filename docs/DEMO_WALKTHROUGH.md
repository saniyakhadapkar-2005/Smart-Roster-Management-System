# RosterIQ - 3-5 minute demo walkthrough (script)

Start: `streamlit run frontend/app.py`. Log in with Role = Admin (sani / sani@123) or Role = Employee (type an employee name, e.g. Employee 5).

| Time | Page | What to show / say |
|---|---|---|
| 0:00 | Login → **Dashboard** | "RosterIQ - Intelligent Workforce Planning. Conflict-Free Scheduling." Point at the real numbers for January 2027: 30 employees, 10 brands, 30 processes, 3 pods, **719 roster assignments**, 83.6% coverage, 0 conflicts, 141 coverage gaps. Charts update when the month changes. |
| 0:40 | **Employees** | Search/filter, open *Details & edit*: pod, primary processes, weekly offs. Delete asks for confirmation; employees with roster history are deactivated, never silently erased. |
| 1:00 | **Brands & Processes** | Create a brand + process, set per-weekday minimum staff, working days and the "works public holidays" rule. No code change needed. |
| 1:20 | **Availability & Leave** | Weekly availability grid, apply leave, approve/reject (warns if the employee is already rostered), public holidays, comp-offs. |
| 1:50 | **Backup Resources** | Add a backup as *Pending Training* → it is **never** used by the scheduler until set to *Active*. Mark an emergency reserve. |
| 2:15 | **Roster** | Pick February 2027 → *Generate roster* (Draft). Calendar shows brand per day, OFF / LV / CO markers. Filters by brand/process/pod/employee. Run *Generate* again: 0 new entries (no duplicates). |
| 3:00 | **Roster → Edit assignments** | Choose an unsuitable replacement → **rejected with exact reasons** (e.g. "Employee is not assigned…", "weekly off on Friday"). Choose a ✅ replacement → saved; see it in *Audit history*. |
| 3:30 | **Conflicts & Coverage** | Gap table with *why uncovered*; pick a gap → unavailable primaries, eligible/ineligible backups; assign an eligible employee with one click. |
| 4:10 | **Roster → Publish** | Publish (blocked while conflicts exist). Published rosters are locked; generation refuses to overwrite them. |
| 4:30 | **Reports → Settings** | Download CSV / Excel / PDF. Settings: max consecutive working days (rest rule), DB info, backup snapshot, user management. |
