# Git Basics

## The three areas
Git tracks files in three places: the working tree (files on disk), the staging area (what will go into the next commit) and the repository history. `git add` moves changes into staging, `git commit` records the staged snapshot, and `git status` shows what is in each area.

## Undoing things
`git restore file` discards uncommitted changes to a file. `git restore --staged file` unstages it but keeps the edits. `git revert <commit>` creates a new commit that undoes an earlier one, which is the safe way to undo something already pushed. `git reset --hard` throws away work and should be used with care.

## Branches
A branch is a movable pointer to a commit. `git switch -c feature` creates and switches to a new branch; `git merge feature` brings its commits into the current branch.
