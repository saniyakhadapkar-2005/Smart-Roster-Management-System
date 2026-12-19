# RosterIQ - Test Results (auth, roles, conflicts, coverage fix)

Produced by actually running the commands (Python 3.12, Streamlit 1.68, FastAPI 0.168).

## Summary
* `pytest -v`: **101 passed, 0 failed**
* Browser UI test (headless Chromium, real Streamlit app, login enabled): **26/26 checks passed**
* Shipped `roster.db`: 13 original tables identical, 719 roster entries intact, exactly 2 users (`sani`, `yatin`).

## 1. Automated tests - `pytest -v`
Tests run on a temporary copy of the database; the real database is never modified.

```
tests/test_api_reports.py::test_health_and_docs PASSED
tests/test_api_reports.py::test_dashboard_numbers_are_real PASSED
tests/test_api_reports.py::test_crud_status_codes PASSED
tests/test_api_reports.py::test_roster_endpoints PASSED
tests/test_api_reports.py::test_exports_csv_excel_pdf PASSED
tests/test_api_reports.py::test_report_dataframes PASSED
tests/test_auth_roles.py::test_admin_login_sani PASSED
tests/test_auth_roles.py::test_admin_login_yatin PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[sani-wrong] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[sani-] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[sani-None] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[yatin-sani@123] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[sani-yatin@123] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[root-sani@123] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[-] PASSED
tests/test_auth_roles.py::test_invalid_admin_credentials[admin-admin] PASSED
tests/test_auth_roles.py::test_role_dropdown_is_not_trusted PASSED
tests/test_auth_roles.py::test_exactly_two_admins_hashed_and_idempotent PASSED
tests/test_auth_roles.py::test_existing_account_with_same_username_is_reconciled_and_others_cannot_be_admin PASSED
tests/test_auth_roles.py::test_employee_login_valid_active_name PASSED
tests/test_auth_roles.py::test_employee_login_invalid_name_and_no_fake_records PASSED
tests/test_auth_roles.py::test_inactive_employee_cannot_login PASSED
tests/test_auth_roles.py::test_duplicate_names_require_email PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[0] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[1] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[2] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[3] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[4] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[5] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[6] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[7] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[8] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[9] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[10] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[11] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[12] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[13] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[14] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[15] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[16] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[17] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[18] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[19] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[20] PASSED
tests/test_auth_roles.py::test_employee_cannot_use_admin_services[21] PASSED
tests/test_auth_roles.py::test_admin_actor_passes_the_same_guards PASSED
tests/test_auth_roles.py::test_employee_cannot_read_other_employees PASSED
tests/test_auth_roles.py::test_employee_submits_own_leave_only_as_pending PASSED
tests/test_auth_roles.py::test_employee_cannot_approve_or_reject_leave PASSED
tests/test_auth_roles.py::test_admin_approves_and_rejects_with_history PASSED
tests/test_auth_roles.py::test_admin_cannot_approve_own_employee_leave_if_acting_as_that_employee PASSED
tests/test_auth_roles.py::test_approved_leave_respected_pending_not PASSED
tests/test_auth_roles.py::test_api_login_and_removed_registration PASSED
tests/test_auth_roles.py::test_api_admin_has_full_access PASSED
tests/test_auth_roles.py::test_api_employee_is_confined_to_own_data PASSED
tests/test_auth_roles.py::test_api_forged_or_tampered_tokens_rejected PASSED
tests/test_backups.py::test_backup_validation_and_duplicates PASSED
tests/test_backups.py::test_only_active_backups_are_scheduled PASSED
tests/test_backups.py::test_backup_availability_is_checked PASSED
tests/test_backups.py::test_emergency_reserve_used_after_regular_backup PASSED
tests/test_conflicts_coverage.py::test_existing_roster_has_no_conflicts_and_known_gaps PASSED
tests/test_conflicts_coverage.py::test_weekly_off_conflict_has_full_detail PASSED
tests/test_conflicts_coverage.py::test_leave_compoff_holiday_closed_process PASSED
tests/test_conflicts_coverage.py::test_mismatch_and_cross_brand_and_rest PASSED
tests/test_conflicts_coverage.py::test_coverage_gap_explained_with_backup_suggestions PASSED
tests/test_conflicts_coverage.py::test_validate_assignment_dry_run PASSED
tests/test_crud.py::test_employee_crud PASSED
tests/test_crud.py::test_employee_with_history_is_deactivated_not_deleted PASSED
tests/test_crud.py::test_brand_and_process_crud PASSED
tests/test_crud.py::test_brand_with_history_is_closed_not_deleted PASSED
tests/test_crud.py::test_pod_crud PASSED
tests/test_crud.py::test_new_records_work_without_code_changes PASSED
tests/test_database.py::test_database_connection_and_counts PASSED
tests/test_database.py::test_all_original_records_preserved_exactly PASSED
tests/test_database.py::test_january_2027_roster_intact PASSED
tests/test_database.py::test_migration_is_idempotent PASSED
tests/test_database.py::test_new_tables_and_periods_exist PASSED
tests/test_leave_availability.py::test_leave_lifecycle PASSED
tests/test_leave_availability.py::test_leave_approval_warns_when_already_rostered PASSED
tests/test_leave_availability.py::test_weekly_availability_changes_eligibility PASSED
tests/test_leave_availability.py::test_public_holidays_and_comp_offs PASSED
tests/test_reconcile_gaps.py::test_stale_roster_creates_conflicts_with_root_cause_then_reconcile_fixes_them PASSED
tests/test_reconcile_gaps.py::test_holiday_and_rest_changes_are_reconciled PASSED
tests/test_reconcile_gaps.py::test_deactivated_employee_and_closed_process_conflicts_reconcile PASSED
tests/test_reconcile_gaps.py::test_reconcile_prefers_eligible_active_backup PASSED
tests/test_reconcile_gaps.py::test_published_roster_is_not_reconciled PASSED
tests/test_reconcile_gaps.py::test_every_existing_gap_is_explained_and_none_is_avoidable PASSED
tests/test_reconcile_gaps.py::test_gap_report_and_no_fabricated_backups PASSED
tests/test_reconcile_gaps.py::test_recommendations_are_suggestions_and_backups_close_gaps_only_when_active PASSED
tests/test_reconcile_gaps.py::test_dashboard_metrics_match_database PASSED
tests/test_reconcile_gaps.py::test_migration_on_original_database_preserves_everything_and_is_idempotent PASSED
tests/test_roster.py::test_generation_creates_valid_draft_without_duplicates PASSED
tests/test_roster.py::test_existing_january_roster_is_never_overwritten PASSED
tests/test_roster.py::test_regenerate_requires_confirmation_and_keeps_manual_edits PASSED
tests/test_roster.py::test_published_roster_is_never_overwritten PASSED
tests/test_roster.py::test_publish_blocked_by_conflicts_and_empty_months PASSED
tests/test_roster.py::test_rest_rule_never_violated_by_generator PASSED
tests/test_roster.py::test_roster_filters_and_audit PASSED
tests/test_roster.py::test_manual_edit_valid_saves_and_audits PASSED
tests/test_roster.py::test_manual_edit_invalid_is_rejected_with_clear_reasons PASSED
tests/test_roster.py::test_manual_add_and_remove PASSED

======================== 101 passed, 1 warning in 7.41s ========================
```

## 2. Browser UI test (stale-roster and duplicate-name scenarios prepared on a temporary copy)
```
PASS login page has branding, Role, Username, Password, Login 
PASS role dropdown has exactly Admin / Employee ['Admin', 'Employee']
PASS wrong admin password rejected 
PASS another admin's password rejected 
PASS employee name on Admin tab rejected 
PASS unknown employee rejected 
PASS inactive employee rejected 
PASS sani logs in as Admin 
PASS admin sees all 10 pages ['dashboard\n\nDashboard', 'groups\n\nEmployees', 'storefront\n\nBrands & Processes', 'hub\n\nPods', 'event_available\n\nAvailability & Leave', 'shield_person\n\nBackup Resources', 'calendar_month\n\nRoster', 'rule\n\nConflicts & Coverage', 'analytics\n\nReports', 'settings\n\nSettings']
PASS dashboard shows new metrics 
PASS stale roster shows conflicts with root cause 
PASS Resolve all conflicts works 
PASS gap analysis shows why gaps exist 
PASS backup recommendations render 
PASS settings lists only authorised admins 
PASS sign out returns to login 
PASS yatin logs in as Admin 
PASS employee logs in (no password) 
PASS employee sees ONLY their 3 pages ['My Profile', 'My Roster', 'My Leave']
PASS profile shows own data 
PASS my roster shows only own schedule 
PASS employee submits own leave (Pending) 
PASS duplicate leave request rejected 
PASS no approve/reject controls for employee 
PASS duplicate name asks for email 
PASS duplicate name logs in with email 
26/26 UI checks passed
```

## 3. Coverage of the 16 requested test areas
1 admin `sani` / 2 admin `yatin` / 3 invalid admin credentials / 4 valid employee name / 5 invalid employee name / 6 inactive employee /
7 employee blocked from admin services + admin API + pages / 8 employee blocked from other employees' records / 9 employee submits own leave /
10 employee cannot approve / 11 admin approves & rejects (with audit) / 12 conflict validation + reconciliation /
13 gap calculation and explanation / 14 backup eligibility + recommendations / 15 publish & lock / 16 migration + data preservation.

## 4. Not covered
Concurrent users, load, non-SQLite databases, deployment.
