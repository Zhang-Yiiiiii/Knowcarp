"""Admin module — credential verification removed in favour of DB + bcrypt.

Admin login is now handled by endpoints/admin.py which queries the users
table via user_store + verify_password.
"""
