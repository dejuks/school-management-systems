export const OFFICE = ["admin", "principal", "director", "registrar", "auditor"];
export const STAFF = [...OFFICE, "teacher", "accountant", "receptionist", "librarian"];
const MONEY = ["accountant", "principal", "admin", "auditor"];
const TEACH = ["teacher", "director", "principal"];
const CLASS = [...OFFICE, "teacher", "parent", "student"];
const OPS = ["admin", "principal", "registrar", "director", "auditor"];
const STOCK = ["admin", "principal", "accountant", "auditor"];
const HR = ["admin", "principal", "auditor"];

export type Item = [href: string, label: string, roles: string[]];
export type Group = { label: string; icon: string; items: Item[] };

/** The whole menu. An empty role list means everybody. Pages check permission again on the server. */
export const NAV: Group[] = [
  { label: "Home", icon: "home", items: [["/", "Home", []]] },
  { label: "Front office", icon: "desk", items: ["enquiries:Enquiries", "visitors:Visitors", "calls:Phone calls", "post:Letters", "complaints:Complaints"].map((x) => { const [k, v] = x.split(":"); return [`/front-office?tab=${k}`, v, ["receptionist", "registrar", "principal", "admin", "auditor"]]; }) },
  { label: "Students", icon: "people", items: [["/students/new", "Register student", ["registrar", "principal", "teacher"]], ["/registration", "Registration period", OFFICE], ["/students", "Student list", [...OFFICE, "teacher"]], ["/admissions", "Admissions", OFFICE], ["/students/import", "Import from Excel", ["registrar", "principal"]], ["/promotion", "Promotion", OFFICE]] },
  { label: "Teachers", icon: "cap", items: [["/teachers", "Teacher list", OFFICE], ["/teachers/new", "Add teacher", ["admin", "principal", "director"]], ["/setup?tab=teachers", "Classes and teachers", ["admin", "principal", "director"]]] },
  { label: "Attendance", icon: "check", items: [["/attendance", "Student attendance", ["principal", "director", "teacher", "registrar", "auditor"]], ["/scan", "Scan ID cards", ["principal", "director", "teacher", "registrar", "receptionist"]], ["/leave?kind=student", "Student leave", ["principal", "director", "teacher", "admin", "auditor", "parent", "student"]]] },
  { label: "Fees", icon: "money", items: [["/fees?tab=collect", "Collect fees", MONEY], ["/fees?tab=invoices", "Invoices", MONEY], ["/fees?tab=receipts", "Receipts", MONEY], ["/fees?tab=plans", "Fee plans", MONEY], ["/fees?tab=discounts", "Discounts", MONEY], ["/fees?tab=adjustments", "Adjustments", MONEY], ["/fees?tab=names", "Fee names", MONEY]] },
  { label: "Income and expenses", icon: "chart", items: [["/finance?tab=report", "Summary", MONEY], ["/finance?tab=income", "Income", MONEY], ["/finance?tab=expense", "Expenses", MONEY], ["/finance?tab=categories", "Categories", MONEY]] },
  { label: "Examinations", icon: "pen", items: [["/marks", "Marks", [...OFFICE, "teacher"]], ["/results", "Results", [...OFFICE, "teacher"]], ["/corrections", "Mark corrections", ["principal", "director", "teacher", "auditor"]], ["/exams", "Exam timetable", CLASS], ["/certificates?tab=admit", "Admit cards", ["admin", "principal", "registrar", "director"]], ["/public-exams", "Grade 6, 8 and 12 exams", OFFICE]] },
  { label: "Online exams", icon: "screen", items: [["/online-exams", "Online exams", CLASS], ["/questions", "Question bank", TEACH]] },
  { label: "Academics", icon: "grid", items: [["/timetable", "Class timetable", CLASS], ["/setup?tab=sections", "Sections", ["admin", "principal", "director"]], ["/setup?tab=subjects", "Subjects", ["admin", "principal", "director"]], ["/setup?tab=curriculum", "Curriculum", ["admin", "principal", "director"]]] },
  { label: "Lesson plan", icon: "list", items: [["/lesson-plan?tab=topics", "Lessons and topics", [...OFFICE, "teacher"]], ["/lesson-plan?tab=status", "Syllabus progress", [...OFFICE, "teacher"]]] },
  { label: "Homework", icon: "book", items: [["/homework", "Homework", CLASS]] },
  { label: "Study material", icon: "file", items: [["/materials", "Study material", CLASS]] },
  { label: "Online courses", icon: "video", items: [["/courses", "Courses", CLASS], ["/live-classes", "Live classes", [...CLASS, "accountant", "librarian", "receptionist"]]] },
  { label: "Behaviour", icon: "flag", items: [["/behaviour?tab=incidents", "Behaviour records", CLASS], ["/behaviour?tab=points", "Points", [...OFFICE, "teacher"]], ["/behaviour?tab=types", "Types", ["admin", "principal", "director"]]] },
  { label: "Staff", icon: "badge", items: [["/staff", "Staff directory", STAFF], ["/staff-attendance", "Staff attendance", ["admin", "principal", "director", "auditor"]], ["/leave?kind=staff", "Staff leave", STAFF], ["/payroll", "Payroll", ["accountant", "principal", "admin"]], ["/payslips", "My payslips", STAFF], ["/staff-setup?tab=departments", "Staff setup", HR]] },
  { label: "Communicate", icon: "horn", items: [["/notices", "Notice board", []], ["/messages", "Email and SMS", ["admin", "principal", "registrar", "auditor"]], ["/messages/rules", "What parents are told", ["admin", "principal", "registrar"]], ["/messages/phone", "Phone for SMS", ["admin", "principal", "registrar"]], ["/chat", "Chat", [...STAFF, "parent"]], ["/calendar", "Calendar", []], ["/tasks", "To do", []], ["/notifications", "Notifications", []]] },
  { label: "Library", icon: "shelf", items: [["/library?tab=books", "Books", []], ["/library?tab=loans", "Loans", []], ["/library?tab=issue", "Issue a book", ["librarian"]]] },
  { label: "Inventory", icon: "box", items: [["/inventory?tab=items", "Items", STOCK], ["/inventory?tab=in", "Stock received", STOCK], ["/inventory?tab=out", "Items given out", STOCK], ["/inventory?tab=categories", "Categories", STOCK], ["/inventory?tab=stores", "Stores", STOCK], ["/inventory?tab=suppliers", "Suppliers", STOCK]] },
  { label: "Transport", icon: "bus", items: [["/transport?tab=riders", "Students on buses", [...OPS, "parent", "student"]], ["/transport?tab=routes", "Routes", OPS], ["/transport?tab=stops", "Stops", OPS], ["/transport?tab=vehicles", "Vehicles", OPS]] },
  { label: "Hostel", icon: "bed", items: [["/hostel?tab=stays", "Students in rooms", OPS], ["/hostel?tab=rooms", "Rooms", OPS], ["/hostel?tab=hostels", "Hostels", OPS]] },
  { label: "Certificates", icon: "medal", items: [["/certificates?tab=issue", "Issue certificates", ["admin", "principal", "registrar"]], ["/certificates?tab=templates", "Certificate texts", ["admin", "principal", "registrar"]], ["/certificates?tab=cards", "ID cards", ["admin", "principal", "registrar"]]] },
  { label: "Documents", icon: "file", items: [["/papers", "Print documents", [...OFFICE, "teacher"]], ["/approvals", "Approvals", STAFF], ["/approvals/steps", "Approval steps", OFFICE]] },
  { label: "Website", icon: "globe", items: [["/website-design", "Design and on or off", ["admin", "principal"]], ["/website?tab=pages", "Pages", ["admin", "principal"]], ["/website?tab=posts", "News and pictures", ["admin", "principal"]]] },
  { label: "Alumni", icon: "star", items: [["/alumni", "Alumni", [...OPS, "receptionist"]]] },
  { label: "Reports", icon: "chart", items: [["/reports", "Reports", [...OFFICE, "accountant", "librarian"]]] },
  { label: "Administration", icon: "gear", items: [["/year-steps", "School year, step by step", [...OFFICE, "accountant"]], ["/setup?tab=school", "School profile", ["admin", "principal", "director"]], ["/setup?tab=years", "Years and terms", ["admin", "principal", "director"]], ["/setup?tab=plan", "Assessment plan", ["admin", "principal", "director"]], ["/setup?tab=scale", "Grading scale", ["admin", "principal", "director"]], ["/setup?tab=promotion", "Promotion rules", ["admin", "principal", "director"]], ["/ai", "AI helper", ["admin", "principal"]], ["/users", "User accounts", ["admin"]], ["/audit", "Activity log", ["admin", "principal", "auditor"]]] },
];
/** The menu above the schools. */
export const NAV_ABOVE: Group[] = [
  { label: "Overview", icon: "home", items: [["/", "Overview", []]] },
  { label: "Schools", icon: "cap", items: [["/schools", "School list", []], ["/schools/new", "Add school", ["platform"]]] },
  { label: "Places", icon: "globe", items: [["/areas", "Places", ["platform"]]] },
  { label: "Grade 6, 8 and 12 exams", icon: "medal", items: [["/public-exams", "Grade 6, 8 and 12 exams", []]] },
  { label: "Approvals", icon: "check", items: [["/approvals", "School documents to approve", ["officer"]]] },
  { label: "Education offices", icon: "badge", items: [["/offices", "Education offices", ["platform"]]] },
  { label: "AI", icon: "chat", items: [["/ai-platform", "AI", ["platform"]]] },
  { label: "Backup", icon: "box", items: [["/backup", "Backup", ["platform"]]] },
];
/** The tab a page opens with when the address names none. */
export const FIRST_TAB: Record<string, string> = { "/front-office": "enquiries", "/fees": "collect", "/finance": "report", "/library": "books", "/setup": "school", "/inventory": "items", "/transport": "riders", "/hostel": "stays", "/certificates": "issue", "/behaviour": "incidents", "/lesson-plan": "topics", "/website": "pages", "/staff-setup": "departments" };
