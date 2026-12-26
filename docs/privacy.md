# Data and privacy

- Everything is stored in `~/.antar/`, readable only by you. Passwords and tokens are in `secrets.json` in plain text. Antar has no server and no telemetry.
- Antar contacts only LinkedIn, Gmail and the AI provider you chose. While its page is open, it also asks PyPI every few hours for the latest version, without any data about you.
- The web page is reachable only from your own computer, and only with the link that the icon or `antar ui` opens. It never shows saved passwords or keys.
- **Setup** sends your whole CV text to the AI provider, to fill your profile.
- **Runs** send the posts, your profile, your notes and your CV text. Address, nationality, date of birth and expected salary are left out, and added only for a post that asks for them. Your current salary is never put in these requests or in an email.
- **Your CV file is attached as it is**, unless `tailor_cv` is on. Anything printed in it reaches every employer.
- **Tailored CVs** are stored in `~/.antar/cvs/`. They show your name, email, phone, city and links. Address, nationality and date of birth are added only if the post asks for them, and salaries never.
