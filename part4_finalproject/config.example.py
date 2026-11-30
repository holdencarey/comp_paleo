# config.example.py — template for config.py (this template IS committed)
#
# Copy it once:   cp config.example.py config.py
# config.py is listed in .gitignore and must never be committed.
#
# "postgresql:///tiputini_final" means: connect over the local socket, as your
# Linux user, to the database tiputini_final. No password is needed because
# psql already works for you without one (peer authentication).
# This URL form works for both psycopg2 (the loader) and SQLAlchemy (the report).
DSN = "postgresql:///tiputini_final"
