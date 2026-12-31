"""How often the right passage is among the first five results (FR-35, target 85%).

The 25 passages and 50 questions were written for this project. The questions avoid the words of
the passage where they can. Real lectures are longer and less tidy, so expect less there."""

from tests.conftest import Student

COURSE = [
    (
        "Unit testing runs one function or class in isolation, usually written by the developer who wrote the code.",
        "Who normally checks a single class on its own?",
        "What do we call checks on the smallest piece of a program?",
    ),
    (
        "Integration testing combines modules and looks for faults in the interfaces between them.",
        "How do we find problems where two modules meet?",
        "Which activity comes after modules work alone and must work together?",
    ),
    (
        "System testing evaluates the complete product against its requirements in a realistic environment.",
        "At which stage is the whole product examined?",
        "What is compared with the requirements at the end of development?",
    ),
    (
        "Acceptance testing is performed by the customer to decide whether to take delivery.",
        "How does a client decide to accept the software?",
        "Which checks do end users carry out before delivery?",
    ),
    (
        "Regression testing repeats earlier tests after a change, to detect newly broken behaviour.",
        "Why run old checks again after fixing a bug?",
        "How can we notice that a modification damaged something that worked?",
    ),
    (
        "Smoke testing is a quick check that the main functions of a build work before deeper testing begins.",
        "What short check tells us a new build is worth examining?",
        "What is done first with a fresh build?",
    ),
    (
        "Boundary value analysis picks inputs at the edges of a range, because faults cluster there.",
        "Why test 0, 1, 100 and 101 for a field that allows 1 to 100?",
        "Which technique concentrates on the limits of valid input?",
    ),
    (
        "Equivalence partitioning divides inputs into classes that the program should treat the same way, and tests one value of each.",
        "How can one value stand for a whole group of inputs?",
        "Which method reduces the number of cases by grouping similar data?",
    ),
    (
        "Statement coverage is the share of code lines that the tests execute at least once.",
        "How do we measure which lines ran during the tests?",
        "What does it mean if every line was executed?",
    ),
    (
        "Branch coverage requires that each decision takes both its true and its false outcome.",
        "Which measure needs both outcomes of an if?",
        "Is executing every line enough, or must each decision go both ways?",
    ),
    (
        "Mutation testing plants small faults in the code and counts how many the test suite detects.",
        "How can we judge whether our tests are any good by breaking the program on purpose?",
        "What is a mutant in software quality?",
    ),
    (
        "Cyclomatic complexity counts independent paths through a function, computed as edges minus nodes plus two.",
        "How do I calculate the number of independent paths?",
        "Which number tells how complicated the control flow is?",
    ),
    (
        "Static analysis examines source code without running it, and can report unused variables or possible null references.",
        "How can defects be found without executing the program?",
        "Which tools warn about variables that are never used?",
    ),
    (
        "A code review is a reading of a change by colleagues before it is merged. It finds defects and spreads knowledge.",
        "Why should teammates read my change?",
        "What happens before a change is merged?",
    ),
    (
        "A formal inspection has a moderator, an author, a reader and a recorder, and follows defined entry and exit criteria.",
        "Which roles take part in a formal meeting to examine a document?",
        "Who writes down the defects in an inspection?",
    ),
    (
        "Verification asks whether we are building the product right. Validation asks whether we are building the right product.",
        "What is the difference between verification and validation?",
        "Which activity checks that customers really need what we make?",
    ),
    (
        "The cost of fixing a defect rises steeply the later it is found, and is highest after release.",
        "Why is it cheaper to find mistakes early?",
        "When is a bug most expensive?",
    ),
    (
        "Defect density is the number of confirmed defects divided by the size of the software, often per thousand lines.",
        "How do we compare the number of bugs in programs of different sizes?",
        "What is meant by bugs per KLOC?",
    ),
    (
        "Mean time between failures is the average operating time from one failure to the next, a measure of reliability.",
        "How is reliability expressed as an average running time?",
        "What does MTBF stand for?",
    ),
    (
        "Load testing measures behaviour under the expected number of users, while stress testing goes beyond it until the system breaks.",
        "How do we see what happens when far too many people use the site?",
        "How do load and stress tests differ?",
    ),
    (
        "Penetration testing simulates an attacker to find weaknesses that could be exploited.",
        "How can we check security by behaving like a hacker?",
        "Which activity looks for exploitable weaknesses?",
    ),
    (
        "Usability testing watches representative users perform tasks to discover where they struggle.",
        "How do we learn where people get confused by the interface?",
        "Why observe real users while they complete a task?",
    ),
    (
        "Continuous integration builds and tests the software automatically each time someone pushes a change.",
        "What runs automatically after each push?",
        "How can a team discover broken builds within minutes?",
    ),
    (
        "ISO 25010 describes product quality with characteristics such as functional suitability, reliability, security and maintainability.",
        "Which international standard lists quality characteristics?",
        "What are the characteristics of a good software product?",
    ),
    (
        "Test-driven development writes a failing test first, then the simplest code that passes, and then refactors.",
        "In which approach is the test written before the code?",
        "What are the steps of red, green, refactor?",
    ),
]


def test_the_right_passage_is_among_the_first_five(student: Student) -> None:
    course = student.new_course()
    for i, (passage, *_) in enumerate(COURSE):
        student.upload_one(course, f"{i}.txt", passage.encode())
    missed = []
    for passage, *questions in COURSE:
        for question in questions:
            r = student.get(f"courses/{course}/search", params={"q": question, "limit": 5})
            if passage not in [hit["text"] for hit in r.json()["items"][:5]]:
                missed.append(question)
    found = 1 - len(missed) / (2 * len(COURSE))
    print(f"\nFound {found:.0%}. Missed: {missed}")
    assert found >= 0.85
