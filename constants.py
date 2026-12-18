"""Values shared by several modules (single source of truth)."""

CATEGORIES = ("General", "OBC", "SC", "ST", "EWS", "Minority")
GENDERS = ("Male", "Female", "Other")
EDUCATION_LEVELS = ("School", "Undergraduate", "Postgraduate", "Diploma", "PhD")

# Document types a student can upload / a scholarship can require
DOC_TYPES = (
    "marksheet", "income_certificate", "caste_certificate", "id_proof",
    "bonafide_certificate", "disability_certificate", "photo", "other",
)

# Application life-cycle
APPLICATION_STATUSES = ("Submitted", "Under Review", "Approved", "Rejected", "Withdrawn")
DOCUMENT_STATUSES = ("Pending", "Verified", "Rejected")
