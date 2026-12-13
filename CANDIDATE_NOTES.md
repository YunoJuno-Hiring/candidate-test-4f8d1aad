# Candidate Notes

## 1. What Do You Want To Build and Why
Chose task 2 - backend invoices implementation. It aligns closely with my current development experience, and allows me 
to demonstrate my general approach to programming - a focus on defensive programming, ensuring application security
	
## 2. Key Implementation Notes

## 3. Workflow
- Pycharm community for code development
- Git for version control - committing frequently with small atomic changes for audibility and ease of rolling back
- Claude Code (command line, from within the IDE) to help me identify and focus on key areas of the codebase and develop initial feature versions for deeper manual review.

## 4. Next Steps
If more time were available to work on the project, I would prioritize the following areas first:

1. settings.py - security
    1. Move secrets out of the committed `settings.py` file. For production code, this is highly risky. To fix, remove the passwords from git, and rotate the password for the affected db.
    2. EmailUseTLS and EmailUseSSL should be TRUE to support secure communication of invoices
2. seed.py - security
    1. Hardcoded password - confirm if this is safe to commit to git