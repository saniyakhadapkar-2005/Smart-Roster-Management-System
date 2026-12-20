# RosterIQ – Smart Roster Management System

A rule-based employee roster management application designed to automate workforce scheduling, manage employee availability, identify coverage gaps and detect scheduling conflicts.

## Key Features

- **Employee Management:** Manage employee profiles, assignments, availability and status.
- **Brand & Process Management:** Organize brands, operational processes and employee assignments.
- **Pod Management:** Group employees into operational teams.
- **Automated Roster Generation:** Generate monthly rosters using employee assignments and scheduling rules.
- **Leave Management:** Submit, approve and reject leave requests.
- **Backup Resources:** Manage backup employees and their activation status.
- **Conflict Detection:** Identify scheduling conflicts, unavailable employees and coverage gaps.
- **Manual Roster Management:** Validate roster changes before saving them.
- **Reports & Exports:** Generate CSV, Excel and PDF reports.
- **Role-Based Access:** Separate Admin and Employee permissions.

## System Architecture

```text
Admin / Employee
       |
       v
Streamlit Frontend
       |
       v
FastAPI Backend
       |
       v
Business Logic & API Routers
       |
       v
Scheduling Engine
       |
       v
SQLite Database
       |
       v
Roster Generation
       |
       v
Conflict Detection & Coverage Analysis
       |
       v
Dashboard / Reports / Exports
```

## Roster Generation Workflow

1. Admin selects the roster month.
2. The scheduler retrieves employee assignments and working rules.
3. Employee availability, weekly offs, holidays, leaves and comp-offs are checked.
4. Eligible employees are assigned to required brand processes.
5. Scheduling conflicts and coverage gaps are identified.
6. Admin reviews the generated roster and can make validated changes.
7. The roster can be published after review.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Frontend | Streamlit |
| Backend | FastAPI |
| Database | SQLite |
| ORM | SQLAlchemy |
| Data Validation | Pydantic |
| Testing | Pytest |
| Version Control | Git & GitHub |
| Deployment | Render |

## Source Code & Setup

**GitHub Repository:**  
https://github.com/saniyakhadapkar-2005/Smart-Roster-Management-System

**Local Setup:**

1. Clone the repository.
2. Install dependencies using `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and configure the required environment variables.
4. Start the application using `streamlit run frontend/app.py`.

The repository includes an `.env.example` template for configuration. Actual credentials and secret keys must remain private.

## Deployment

**Live Application:**  
https://smart-roster-management-system-couc.onrender.com

The application is deployed on Render Free. SQLite data may not persist across service restarts or redeployments because persistent storage is not configured.

## Assignment Questions – Tell Us How You Think

### 1. How did you model employees, brands, processes, pods, and their relationships?

I used a relational SQLite database. Employees, brands, processes and pods are maintained as separate entities. Assignment tables establish relationships between employees, brands and processes. This structure supports multiple employees per brand and organized team management.

### 2. How does your system generate a roster and determine whether it satisfies the required constraints?

The scheduling engine generates monthly rosters using employee assignments and working rules. It checks employee availability, weekly offs, approved leaves, holidays, comp-offs, duplicate assignments and maximum consecutive working days. Conflicts and coverage gaps are identified for review.

### 3. How did you handle the difference between single-resource brands and brands with multiple employees?

The system supports both through employee-brand assignments. Single-resource brands depend on their assigned employee, while multi-resource brands can use multiple eligible employees. Backup resources can be recommended when the primary employee is unavailable.

### 4. What happens when an employee manages all processes for a brand but is unavailable on a required working day?

The scheduler checks for other eligible employees or active backup resources. If no suitable resource is available, it reports a coverage gap instead of making an invalid assignment. An administrator can review and resolve the gap.

### 5. How does your system handle conflicting requirements or insufficient staffing?

The system validates scheduling rules and identifies conflicts such as overlapping assignments, employee unavailability, rest-rule violations and insufficient coverage. Administrators can review the conflict details and take corrective action.

### 6. Which parts of the process did you automate, and which did you leave under human control? Why?

Roster generation, eligibility checks, conflict detection, coverage analysis and manual-edit validation are automated. Leave approval, backup activation, conflict resolution and roster publishing remain under administrator control to ensure operational decisions receive human review.

### 7. If the company doubled its team and brand count, what would you change about your solution?

I would migrate from SQLite to PostgreSQL, optimize database queries and indexes, improve scheduling performance, introduce background processing for large roster-generation tasks and add monitoring and automated backups.

### 8. If you had one additional week to work on this, what would you improve first?

I would prioritize persistent database storage, backup allocation, improved coverage-gap resolution, additional edge-case testing and deployment monitoring to make the application more reliable and scalable.




##screenshots
1. Login Page :

<img width="1500" height="1000" alt="01_login_admin" src="https://github.com/user-attachments/assets/c675de16-704d-4d50-b0a4-06b54a9978a7" />


2. Admin Dashboard :

<img width="1500" height="1000" alt="03_admin_dashboard" src="https://github.com/user-attachments/assets/d6ddced1-c4c1-42c1-9b1b-388582127a85" />

3. Gap Analysis :

<img width="1500" height="1000" alt="04_gap_analysis" src="https://github.com/user-attachments/assets/a7372391-cfb8-4952-8282-8ac923e16603" />

4. Employee Leave :

<img width="1500" height="1000" alt="08_employee_leave" src="https://github.com/user-attachments/assets/c41ba043-b6d4-42d7-872d-512022ac5e40" />






