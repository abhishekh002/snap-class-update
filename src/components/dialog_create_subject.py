import streamlit as st
from src.database.db import create_subject
from src.ui import show_html


def normalize_subject_fields(subject_code, subject_name, section):
    normalized_code = " ".join(str(subject_code or "").strip().upper().split()).replace(" ", "")
    normalized_name = " ".join(str(subject_name or "").strip().split())
    normalized_section = " ".join(str(section or "").strip().upper().split())
    return normalized_code, normalized_name, normalized_section


def validate_subject_fields(subject_code, subject_name, section):
    if not subject_code:
        return "Please enter a subject code."
    if len(subject_code) > 32:
        return "Subject code must be 32 characters or fewer."
    if not subject_name:
        return "Please enter a subject name."
    if len(subject_name) < 2:
        return "Subject name must contain at least 2 characters."
    if len(subject_name) > 100:
        return "Subject name must be 100 characters or fewer."
    if not section:
        return "Please enter a section."
    if len(section) > 20:
        return "Section must be 20 characters or fewer."
    return None


@st.dialog('Create New Subject')
def create_subject_dialog(teacher_id):
    show_html("dialogs/create_subject.html")
    sub_id = st.text_input('Subject Code', placeholder='#702EA', max_chars=32)
    sub_name = st.text_input(
        'Subject Name',
        placeholder='DATA SCIENCE & ARTIFICIAL INTELLIGENCE',
        max_chars=100,
    )
    sub_section = st.text_input('Section', placeholder='B', max_chars=20)


    if st.button("Create Subject Now" , type='primary',width='stretch'):
        sub_id, sub_name, sub_section = normalize_subject_fields(
            sub_id,
            sub_name,
            sub_section,
        )
        validation_error = validate_subject_fields(sub_id, sub_name, sub_section)
        if validation_error:
            st.warning(validation_error)
            return

        try:
            created = create_subject(sub_id, sub_name, sub_section, teacher_id)
            if not created:
                st.error("The subject could not be created. Please try again.")
                return
            st.toast('Subject created successfully!')
            st.rerun()
        except ValueError as exc:
            st.warning(str(exc))
        except Exception as exc:
            error_text = str(exc).lower()
            if "duplicate" in error_text or "23505" in error_text:
                st.error("A subject with this code already exists.")
            else:
                st.error("Unable to create the subject. Please try again.")
