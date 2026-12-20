import streamlit as st
from src.database.db import create_subject
from src.ui import show_html

@st.dialog('Create New Subject')
def create_subject_dialog(teacher_id):
    show_html("dialogs/create_subject.html")
    sub_id = st.text_input('Subject Code',placeholder='#702EA')
    sub_name = st.text_input('Subject Name',placeholder='DATA SCIENCE & ARTIFICIAL INTELLIGENCE')
    sub_section = st.text_input('Section',placeholder='B')


    if st.button("Create Subject Now" , type='primary',width='stretch'):
        if sub_id and sub_name and sub_section:
            try:
                create_subject(sub_id,sub_name,sub_section,teacher_id)
                st.toast('Subject created successfully!')
                st.rerun()
            except Exception as e:
                st.error(f"Error: {e}")
        else:
            st.warning('Please fill in all fields.')
