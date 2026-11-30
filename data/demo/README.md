# Demonstration files (fictional)

`jordan_ellery_fictional_resume.pdf`: a normal-looking one-page PDF résumé for **Jordan Ellery, an invented person**,
labelled FICTIONAL TEST DATA inside the document. It reuses the synthetic Renata Okafor résumé
(`data/candidate/profiles/renata_okafor_resume.txt`) with a different name and fictional contact details
(`example.com`, a 555 number). Use it to demonstrate uploading a PDF profile (Jobs → Upload profile).

What the upload keeps (checked by `tests/test_pdf_upload.py` and the browser check of 2026-11-30): three roles with
their dates and bullets, two projects, the degree, three certifications (the Green Belt line keeps "exam NOT taken"),
and four skill groups. Name, email, phone and location become contact details, never evidence. Uploading the same file
again is recognised as identical content and offers to open the existing profile.

Because the experience is Renata's, a search for Jordan finds Renata-like jobs. Jordan is a separate profile with no
history of its own; nothing is copied from Renata.
