# EduForge final demo: the narration

This file is the source of truth. The subtitle cues, the scene list and the cue
sheet are generated from it, so a sentence changed here changes the video.

Each scene is a `## Scene N. Title` heading, a `target:` line giving the number
of seconds the scene must last at least, and then the words to read. The words
are read at about 140 words a minute, starting half a second into the scene.

---

## Scene 1. Title
target: 10

This is EduForge, an AI-assisted tool that helps AURAK instructors turn an approved syllabus into checked teaching materials and assessments.

## Scene 2. The problem
target: 33

Instructors spend hours writing quizzes, assignments and answer keys by hand. The syllabus that should guide this work often contradicts itself: a midterm worth twenty-five percent in one table and twenty percent in another. And for accreditation, every assessment has to trace back to the course and program learning outcomes. General AI chat tools can write questions, but they don't know the syllabus, don't check their own answers, and leave no review trail.

## Scene 3. The idea
target: 13

EduForge connects these steps in one place, and one rule runs through all of it: everything the AI writes stays a draft until a named teacher approves it.

## Scene 4. Access and roles
target: 18

The prototype is protected by an access code. Then you choose a role: the teacher; a program coordinator, such as a department head; or the project team, such as the IT department. Let's start as a teacher.

## Scene 5. Dashboard
target: 11

The dashboard shows what needs attention this term: syllabi to check, questions waiting for review, and approved questions ready to use.

## Scene 6. Upload the syllabus
target: 25

I upload the syllabus for our own course, CENG 411 Software Engineering. EduForge reads it mostly with ordinary code, not AI: the course details, learning outcomes, assessments and weights, the weekly plan, and the program outcome mapping. It shows its progress, and keeps working if I leave the page.

## Scene 7. Things to check
target: 23

Then thirteen rules check the syllabus against itself. Here they found real contradictions: the midterm is worth twenty-five percent in the weight table but twenty percent in the weekly plan, and the homework appears in the plan but has no row in the weight table. EduForge never fixes anything on its own.

## Scene 8. Fix and confirm
target: 32

I fix the midterm with one click, using the same weight everywhere. Another finding I keep, with a short reason, so the decision is on record. Every edit is logged in plain English. With everything settled, I confirm the syllabus for the term. From now on, this confirmed version is what all materials are built from.

## Scene 9. Slides and notes
target: 13

I can also add my own slides and notes. Questions are then grounded in my material, and each one shows the passage it came from.

## Scene 10. Create a quiz
target: 30

Now the main task: preparing an assessment. I pick the first homework straight from the syllabus, and EduForge fills in the weeks and learning outcomes it covers. I ask for three multiple-choice and two short-answer questions, and the model writes them all in one go, in the background.

## Scene 11. Review and approve
target: 26

Each question arrives with automatic checks. A second model call answers every multiple-choice question without seeing the key, to catch wrong answers, and another check confirms that the question fits its learning outcome and level. I edit one question, then approve them. Nothing is final until I do.

## Scene 12. Download
target: 16

The question paper downloads as Word or PDF, with a separate answer key that explains each answer. Approved questions can also be exported in the standard format that Blackboard imports.

## Scene 13. Marking and Blackboard
target: 26

EduForge also assists with marking. It scores multiple-choice answers from the approved key, and suggests marks with quoted evidence for open answers, after removing student names. The teacher confirms every mark before release. The Blackboard connection is built, and waits for IT approval; here it runs against a test version.

## Scene 14. Program coordinator
target: 26

Now as a program coordinator, for example a department head. This read-only view shows how the confirmed courses cover each program outcome. Opening a cell explains which course outcomes support it, and which assessments measure them. Gaps are flagged, and the report exports for accreditation. Questions and marks stay hidden from this role.

## Scene 15. Project team
target: 23

The project team, such as the IT department, sees whether the AI is good enough for a pilot: how often drafts are approved, how much teachers edit them, which checks fail, and the speed and token use of each model call. It says honestly when there is not enough data yet.

## Scene 16. Results
target: 21

Behind the screens: two hundred and fifty-six backend tests and nineteen client tests pass. Every known issue was found in four real AURAK syllabi, extraction was correct on all four hundred and ninety-six test fields, and no accessibility violations were found at desktop or phone width.

## Scene 17. Close
target: 14

Next come a faculty pilot, university sign-in and Blackboard once IT approves, and marking of real student work after data-protection approval. EduForge: faster preparation, with the teacher in control.
