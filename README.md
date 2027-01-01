# School Management System

Next.js frontend, Django REST backend. One system for many schools: government and private, city and rural, kindergarten to Grade 12. Based on ESMS-SRS-001 v1.0.

## Start on Windows

You need Python 3.12 or newer and Node.js 20.9 or newer.

```powershell
.\setup.cmd    # once
.\start.cmd    # every time
```

Open http://localhost:3000. Demo password for every account: `School@2019`

| Username | Role |
|---|---|
| superadmin | Platform administrator: creates schools, places, offices and public exams |
| cityoffice, zoneoffice | Education offices: numbers of Adama city, and of East Shewa zone |
| stars.admin, goda.admin, boku.admin, rift.admin | Administrators of four more example schools |
| stars.teacher, rift.teacher | Teachers with kindergarten classes (letters) |
| admin | System administrator |
| principal | Principal: approves marks, publishes, approves promotion |
| director | Academic director: setup, mark sheets, review |
| registrar | Registrar: admissions, students |
| alemitu | Teacher |
| parent | Parent with two children |
| accountant | Fees, income and expenses |
| receptionist | Front office |
| librarian | Library |
| student | Student |

For real use, start with an empty database: run `migrate`, then `python manage.py setup_platform`. It creates the `superadmin` account, prints its password, and adds a first list of places.

## Update an existing installation

Close the two server windows, copy the new files over the old ones, then run `.\update.cmd`. It makes a backup of the SQLite database, adds the new tables and keeps all records.

## Many schools

1. **Places** (superadmin): city is region, city, sub-city, woreda. Countryside is region, zone, woreda. The names and woreda numbers that come with the system are a start: check them.
2. **Schools, Add school**: name, code, owner, lowest and highest level, woreda, and the first administrator. The levels, usual subjects, school year, marking and promotion rules are filled in at once.
3. The school signs in, completes its **School profile** (logo, colours, phone, position on the map), then adds sections, teachers and students.
4. **Education offices** see numbers of their own area: schools, girls, boys, levels, owners, exam results. They see no student names.

Every record carries its school, and the database layer adds the school filter to every query (`backend/accounts/tenancy.py`). Records made in one school cannot be opened from another. The platform administrator cannot open student records either.

Usernames are shared by all schools. Use the school code for staff, for example `selam.boku`. A parent with children in two schools has one account in each.

The platform administrator creates a school together with its administrator, adds more administrators, gives new passwords, stops one administrator, closes or opens a whole school, and closes or allows its website. A school administrator manages only the own school: profile, logo, colours, people, years and website.

## Teachers and user accounts

These are two different things.

- **Teachers**: the teaching record. Education, field of study, licence, subjects, classes, weekly periods, timetable, status. The administrator, principal and director manage it. A teacher can be here without a login.
- **Administration, User accounts**: who can sign in and with which roles. Only the school's administrator manages it. To give a teacher a login, open the teacher, then **Login**.

When a teacher leaves, give the classes to others first, then change the **Status**. The login stops; the record and old marks stay.

## Registering students

The system administrator does not register students. In `Students, Registration period` the administrator, principal or director sets the first and last day, then chooses teachers and the grades of each one. One teacher can have several grades. Inside the period such a teacher registers students for those grades only, adds their papers and prints the registration form. The registrar and the principal can register on any day.

In `Student list` a teacher first chooses a grade or a section. The choices hold only the classes the teacher is assigned to this year, and during the registration period, under `Grades I register`, the grades of the duty. There the teacher sees names only; the full record opens for students in the own classes.

Registration gives the student number, the class, sign-in accounts for the student and guardians, and the registration fee.

## Levels and marking

- LKG and UKG: letters A, B, C, D. The teacher picks a letter.
- Grades 1 to 12: numbers, for example 94. No letter is shown.
- A school can change this for each level: **School setup, Levels and marking** has numbers, letters, or both.

The usual subjects are a starting list. Compare them with the present list of the education bureau.

## Grade 6, 8 and 12 exams

1. The superadmin adds the exam for a year: subjects, pass mark, dates, and the step that is open.
2. Each school registers its students, enters registration numbers, then results.
3. In Grades 6 and 8 the promotion rule needs a pass in the exam. Change it under **Promotion rules**.
4. After Grade 12 the school records the next step: university, remedial, TVET and others. University needs a passing result.

The pass mark starts at 50%. Check it with the examination office each year.

## Fees

1. **Fee names**: Tuition, Registration, School bus.
2. **Fee plan**: what one grade (or all grades) pays, the due date and the late fine. Choose **Bill** to make the invoices. Prices freeze after that.
3. **Collect fees**: find the student, save the payment, print the receipt. The oldest invoice is paid first. Money above the balance stays as credit.
4. Discounts, changes to an invoice, cancelled invoices and reversed payments need the principal. Nothing is deleted.

Telebirr, CBE Birr and bank payments are recorded by hand with their reference number. Online payment is not connected.

### Registration fee and monthly fees

- A fee plan of the kind "Registration fee" is billed by itself when a student is registered.
- `Fees, Fee plans, Add monthly fee` makes one fee for each chosen month (Ethiopian or Gregorian) and grade. The messenger program bills each month when it starts. A student who joins later does not pay for months that already ended. Government schools have no monthly fee.

## Staff and payroll

1. **Staff directory**: position, department, basic salary, allowances and deductions of every month.
2. **Payroll** (accountant): choose the month, prepare, correct single lines. The principal approves. The accountant marks it as paid, and the cost goes to Expenses.
3. Staff see only their own payslips.

Tax bands, pension shares, and whether pension is taken off before income tax are settings (**School setup**; tax bands under **Staff, Staff setup, Income tax**). Check them with your tax office before the first real payroll.

## Online exams

The teacher writes questions in **Question bank**, makes the exam, chooses its questions and publishes. Objective questions are marked by the system. The marks stay in the online exam: they do not enter the mark sheet by themselves.

## Messages to parents

`start.cmd` opens a third window, ESMS messenger (`python manage.py messenger`). It sends waiting SMS and emails, bills monthly fees and makes reminders. Run exactly one copy and keep it open.

- `Communicate, What parents are told`: for each event (attendance, fee reminder, late fee, exams, results, meetings, notices, homework and more) choose app, SMS and email, the number of days before, and the text. The fee reminder goes out 7 days before the last day unless the school changes it.
- `Communicate, Phone for SMS`: an Android phone with the open source app SMS Gateway for Android sends the SMS from its own SIM. Either the phone is on the same network as this computer, or it is reached through the app maker's server, which then sees the numbers and texts.
- The password of the app is stored in the database as it is, because it is needed for sending. It is never shown again. Protect your backups.
- On a public server set `PHONE_ON_NETWORK=0` (the default when `DEBUG=0`) and use the phone over the internet.
- An SMS that could not go out within a day is dropped. SMS cost airtime: see the daily limit.
- Email: `EMAIL_HOST`, `EMAIL_USER`, `EMAIL_PASSWORD` in `backend/.env`. An SMS company instead of a phone: `SMS_URL`, `SMS_TOKEN`.

## AI helper

Optional. It writes suggestions for messages and notices (Afaan Oromo, Amharic, English), report card comments, and exam questions. A person checks each of them; nothing is saved or sent by itself.

1. Make a key of the Claude API at https://platform.claude.com, and set a spending limit there.
2. Sign in as the platform administrator, open `AI`, enter the key and press `Test the connection`. It is kept in `backend/ai.key`, which is not in git and not in the backup. Or put it in `backend/.env` as `AI_KEY=` and restart; then the portal cannot change it.
3. The administrator or principal of each school: `Administration, AI helper, Switch on`, and the most uses in one month. New schools start switched off.

`AI_SCHOOL_CAP` is the most uses that any school can choose. `AI_MODEL` changes the model. Comments go out as "student 1, student 2" without names. In messages and lessons, known full names, phone numbers and emails are hidden first. Without internet or without a key the system works as before.

## Documents and approval

`Documents, Print documents`: student roster, grade roster, exam results, exam timetable, exam sheets, empty mark sheets, class and teacher timetables, report cards, transcripts, certificates.

Each can be sent for approval. The PDF is kept as it was when sent. Usual steps: director, then principal; government schools also send the grade roster, report cards, transcripts and certificates to their education office. `Approval steps` changes this. An office sees only documents that a school of its area has finished and sent up. Approval is a record beside printing: a document can still be printed without it.

## ID cards and the attendance scanner

**Certificates, ID cards** prints cards with a QR code. **Attendance, Scan** accepts a USB scanner or a typed number. The phone camera works only in Chrome on Android, over HTTPS.

## Website

Every school has its own public website at `/w/CODE`, for example `/w/0030`. The administrator and the principal make it in `Website, Design and on or off`: look, colours, first screen, sections in any order, notice and links. `Save draft` keeps the work private, `Publish` shows it. `Switch off` closes the website: visitors then see only the name of the school and that the website is closed. New schools start switched off. The platform administrator can close the website of a school on the page of that school.

Sections can hold the school's own text and pictures, short points, staff, buttons to other pages, questions and answers, the letter of the principal, numbers, grades, news, dates, gallery, admission and the map. With the AI helper on, `Design it with AI` changes the draft from a description; it never saves or publishes.

Numbers of students and teachers are public only when the school adds the section "School in numbers".

## Backup

The superadmin downloads the whole SQLite database under **Backup**. Schools cannot, because it holds every school. Uploaded files are in `backend/private_media`: copy that folder too. For PostgreSQL use `pg_dump`.

## Hide modules you do not use

**School setup, Menu**. This changes the menu only. It does not remove anyone's access.

## One school year

1. **School setup** (director): year and terms, curriculum, sections, subject teachers, assessment plan, grading scale, promotion rules. Start the year.
2. **Admissions** (registrar): application, review, accept, enroll. The student number and family accounts are created here. Existing students: Students, Import from Excel.
3. **Attendance** (teacher): daily register. Guardians of absent students get a notification.
4. **Marks**: the director prepares mark sheets; the teacher enters and submits; the director reviews; the principal approves.
5. **Results**: the homeroom teacher adds conduct and comments; the principal publishes. Families see results only now. Print report cards.
6. **Mark corrections**: the only way to change a published mark. A second person must approve.
7. **Promotion**, after the last term: calculate, check, approve, move to next year. Create the next year first with "Copy to next year".
8. **School setup, Years**: close the old year, start the new one.

The same steps, checked by the system: `Administration, School year, step by step`. The way of one student from the first grade to graduation is on the student's page under `All grades`. The whole process is described in `SCHOOL-PROCESS.md`.

## How results are calculated

All of it is in `backend/assessment/engine.py`.

- Subject total = sum of (mark / maximum x weight), out of 100.
- Not entered, absent and exempt are different. None becomes zero silently. Absent makes the result incomplete until a make-up mark, unless the school chooses "counts as zero". Exempt assessments are left out and the others are scaled up.
- Term average = average of subject totals, using each subject's weight. Students with an incomplete subject get no average and no rank.
- Yearly subject result = term totals x each term's share. A term that ended before the student enrolled is left out.
- Promotion compares average, failed subjects, attendance and must-pass subjects with the school's rule. If no attendance was recorded, that check is skipped. A decision that differs from the rule needs a reason.

The demo grading scale and promotion rule are examples, not national policy. Set your own before use.

## PostgreSQL

Development uses a SQLite file. For a real school, create a PostgreSQL database, fill `DB_NAME`, `DB_USER` and `DB_PASSWORD` in `backend/.env`, then run `migrate` and `setup_platform`.

## Production

- `backend/.env`: `DEBUG=0`, a `SECRET_KEY`, `ALLOWED_HOSTS`, `FRONTEND_ORIGINS`, `USE_HTTPS=1`.
- Backend: `waitress-serve --listen=127.0.0.1:8000 config.wsgi:application`. Keep port 8000 closed to the outside.
- Frontend: `npm run build`, then `npm start`, behind HTTPS.
- Back up the database and `backend/private_media` (uploaded documents) every day.

## Tests

```powershell
cd backend
.venv\Scripts\python manage.py test
```

## SRS coverage

| Module | State |
|---|---|
| M01 Configuration | Done, with logo and five colour themes. Separate holidays and report-card layouts not included |
| M02 Users and access | Roles, lockout, password reset, activity log done. MFA not included |
| M03 Admission | Done, with enquiries. Admission fees and printed admission letters not included |
| M04 Student records | Done, except photos |
| M05 Guardians | Access per child, results, leave requests and chat with staff done. Consent forms not included |
| M06 Academic structure | Done |
| M07 Timetable | Weekly timetable with conflict checks done. Substitution not included |
| M08 Attendance | Daily and scanned done. Automatic SMS done. Per-period and offline not included |
| M09 Examination, results, promotion | Done. Moderation is by returning the sheet to the teacher |
| M10 Learning | Homework, materials, question bank, online exams, courses, lesson plans and live-class links done |
| M11 Fees | Done, except instalment schedules |
| M12 Payments | Recording, receipts, credit, reversal, daily totals done. Online gateways, cashier closing and bank reconciliation not included |
| M13 Accounting | Income and expenses with categories and monthly summary. No full ledger |
| M14 Communication | Notices, notifications, chat, email and SMS done. SMS is tested with a simulated phone, not a real one |
| M15 Staff and payroll | Done, except recruitment |
| M16 Library | Catalogue, loans, renewals, fines done. Reservations not included |
| M17 Transport | Vehicles, routes, stops, students done. Trip attendance and automatic fares not included |
| M18 Inventory | Stock, suppliers, issue and return done. Asset register, purchase orders and stock counts not included |
| M19 Health and safeguarding | Not included |
| M20 Behaviour | Records, points and parent notification done. Counselling referrals not included |
| M21 Calendar and visitors | Done, except guardian appointments |
| M22 Reports | About 20 reports with CSV, and city, sub-city, zone and woreda numbers done. EMIS census template and validation not included |
| M23 Alumni | Alumni and certificates done. Online transcript requests not included |
| M24 Multi-school | Done: separate data, school accounts, offices. Subscriptions, and moving a student record between two schools, not included |
| M25 Mobile and offline | Works in a phone browser. Offline use not included |
| M26 Helpdesk | Complaints and backup done. Support tickets not included |

Hostel, tasks and the public website are included beyond the SRS.

Interface languages: menus and main labels in Amharic and Afaan Oromoo are in `frontend/lib/i18n.ts`; other text, including most new module names, is English.
