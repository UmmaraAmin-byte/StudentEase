"""What the sample students study. An example for this project, not the scheme of any university."""

from dataclasses import dataclass

PROGRAMMES = {
    "BSE": "BS Software Engineering",
    "BCS": "BS Computer Science",
    "BAI": "BS Artificial Intelligence",
    "BCY": "BS Cyber Security",
}


@dataclass(frozen=True)
class Subject:
    code: str
    title: str
    theory: int
    lab: int
    topics: tuple[str, ...]


def _s(code: str, title: str, theory: int, lab: int, topics: str) -> Subject:
    return Subject(code, title, theory, lab, tuple(topics.split(", ")))


# The codes of subjects with documents and questions are those of the files in `content`.
_COMMON = [
    [
        _s("CSC103", "Programming Fundamentals", 3, 1, "Variables, Loops"),
        _s("CSC110", "Information and Communication Technologies", 2, 1,
           "Computer hardware, Operating systems, Office tools, Internet services"),
        _s("MTH104", "Calculus and Analytic Geometry", 3, 0,
           "Limits, Derivatives, Integrals, Lines and planes"),
        _s("HUM100", "English Comprehension and Composition", 3, 0,
           "Reading, Paragraphs, Essays, Grammar"),
        _s("HUM110", "Islamic Studies", 2, 0, "Beliefs, Worship, Ethics, Society"),
    ],
    [
        _s("CSC241", "Object Oriented Programming", 3, 1, "Classes, Inheritance"),
        _s("CSC102", "Discrete Structures", 3, 0,
           "Logic, Sets and functions, Proofs, Graphs, Counting"),
        _s("PHY121", "Applied Physics", 3, 1,
           "Electric fields, Circuits, Magnetism, Semiconductors"),
        _s("HUM102", "Report Writing Skills", 3, 0,
           "Structure of a report, Sources, Tables and figures, Editing"),
        _s("HUM111", "Pakistan Studies", 2, 0,
           "Independence movement, Constitution, Geography, Economy"),
    ],
    [
        _s("CSC211", "Data Structures and Algorithms", 3, 1, "Lists, Trees"),
        _s("EEE241", "Digital Logic Design", 3, 1,
           "Number systems, Logic gates, Simplification, Flip-flops, Counters"),
        _s("MTH231", "Linear Algebra", 3, 0,
           "Linear systems, Matrices, Determinants, Vector spaces, Eigenvalues"),
        _s("CSC291", "Software Engineering Concepts", 3, 0,
           "Process models, Requirements, Design, Testing, Maintenance"),
        _s("HUM103", "Communication Skills", 3, 0,
           "Presentations, Interviews, Group discussion, Email"),
    ],
    [
        _s("CS-314", "Database Systems", 3, 1, "Queries, Normal forms"),
        _s("CSC301", "Design and Analysis of Algorithms", 3, 0,
           "Divide and conquer, Greedy methods, Dynamic programming, Graph algorithms"),
        _s("MTH262", "Statistics and Probability Theory", 3, 0,
           "Descriptive statistics, Probability, Distributions, Sampling, Hypothesis tests"),
        _s("CSC325", "Computer Organization and Assembly Language", 3, 1,
           "Registers, Instructions, Memory, Interrupts"),
        _s("MGT101", "Introduction to Management", 3, 0,
           "Planning, Organizing, Leading, Controlling"),
    ],
    [
        _s("CS-322", "Operating Systems", 3, 1, "Processes, Memory"),
        _s("CSC339", "Computer Networks", 3, 1, "Routing, Transport"),
        _s("CSC312", "Theory of Automata", 3, 0,
           "Regular languages, Finite automata, Context-free grammars, Turing machines"),
    ],
    [
        _s("CSC462", "Artificial Intelligence", 3, 1, "Search, Learning"),
        _s("CSC336", "Web Technologies", 3, 1,
           "HTML and CSS, JavaScript, Server programming, Databases on the web"),
        _s("MTH375", "Numerical Computations", 3, 0,
           "Errors, Roots of equations, Interpolation, Numerical integration"),
    ],
    [
        _s("CYC303", "Information Security", 3, 0, "Cryptography, Attacks"),
        _s("CSC498", "Senior Design Project I", 0, 3,
           "Proposal, Requirements, Design, First prototype"),
        _s("HUM430", "French", 3, 0, "Greetings, Present tense, Numbers, Everyday talk"),
    ],
    [
        _s("CSC499", "Senior Design Project II", 0, 3,
           "Implementation, Testing, Report, Final presentation"),
        _s("HUM320", "Professional Practices for IT", 3, 0,
           "Ethics, Contracts, Intellectual property, Data protection"),
        _s("SE-412", "Software Quality Engineering", 3, 0, "Testing, Reviews"),
    ],
]  # fmt: skip

_BUSINESS = _s("MGT350", "Entrepreneurship", 3, 0,
               "Ideas, Business model, Finance, Pitching")  # fmt: skip
_SECURITY_LAB = _s("CYC386", "Secure Software Development", 3, 0,
                   "Threat modelling, Secure coding, Code review, Security testing")  # fmt: skip
_OWN: dict[str, dict[int, list[Subject]]] = {
    "BSE": {
        5: [_s("CSE303", "Software Design and Architecture", 3, 0,
               "Design principles, Patterns, Architecture styles, Documentation")],
        6: [_s("CSE305", "Software Requirements Engineering", 3, 0,
               "Elicitation, Analysis, Specification, Change management")],
        7: [_BUSINESS],
        8: [_s("CSE410", "Software Project Management", 3, 0,
               "Estimation, Scheduling, Risks, Teams")],
    },
    "BCS": {
        5: [_s("CSC321", "Microprocessor and Interfacing", 3, 0,
               "Architecture, Instruction set, Timers, Interfaces")],
        6: [_s("CSC441", "Compiler Construction", 3, 0,
               "Lexical analysis, Parsing, Semantic analysis, Code generation")],
        7: [_BUSINESS],
        8: [_s("CSC334", "Parallel and Distributed Computing", 3, 0,
               "Threads, Message passing, Consistency, Clusters")],
    },
    "BAI": {
        5: [_s("AIC354", "Machine Learning Fundamentals", 3, 0,
               "Regression, Classification, Clustering, Evaluation")],
        6: [_s("AIC361", "Computer Vision", 3, 0,
               "Images, Filters, Features, Recognition")],
        7: [_s("AIC370", "Natural Language Processing", 3, 0,
               "Tokens, Language models, Tagging, Translation")],
        8: [_s("AIC475", "Deep Learning", 3, 0,
               "Convolution, Sequence models, Attention, Regularization")],
    },
    "BCY": {
        5: [_s("CYC307", "Digital Forensics", 3, 0,
               "Evidence, Disk analysis, Memory analysis, Reports")],
        6: [_s("CYC331", "Network Security", 3, 0,
               "Firewalls, Tunnels, Intrusion detection, Wireless security")],
        7: [_SECURITY_LAB],
        8: [_s("CYC421", "Ethical Hacking", 3, 0,
               "Scope and permission, Scanning, Exploitation, Reporting")],
    },
}  # fmt: skip


def subjects(programme: str, semester: int) -> list[Subject]:
    return _COMMON[semester - 1] + _OWN[programme].get(semester, [])


def credits(programme: str) -> int:
    return sum(s.theory + s.lab for n in range(1, 9) for s in subjects(programme, n))


_FIRST = """Ahmed Ali Hassan Hussain Bilal Usman Hamza Umar Zain Fahad Saad Talha Danish Faisal
Imran Kamran Adeel Asad Waqas Junaid Shahzaib Arslan Haris Rehan Salman Taimoor Yasir Zeeshan Noman
Ibrahim Ayesha Fatima Maryam Zainab Hira Sana Iqra Amna Mahnoor Rabia Sidra Noor Areeba Laiba Hafsa
Maham Nimra Sadia Bushra Kinza Aqsa Anam Mehak Saba Zara Eman Alina Huda Khadija Sumaira""".split()
_LAST = """Khan Malik Butt Sheikh Qureshi Chaudhry Raza Iqbal Mahmood Aslam Javed Akhtar Siddiqui
Hashmi Bhatti Rana Mirza Farooq Nawaz Abbasi Yousaf Tariq Saleem Anwar Riaz Shah Latif""".split()


def name(number: int) -> str:
    """Invented names. No two of the first 1,620 students share one."""
    at = number - 1
    return f"{_FIRST[at % len(_FIRST)]} {_LAST[(at * 7 + at // len(_FIRST)) % len(_LAST)]}"
