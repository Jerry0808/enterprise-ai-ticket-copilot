from services.llm_service import generate_suggested_reply


reply = generate_suggested_reply(
    subject="Cannot login after password reset",
    description=(
        "I reset my password twice, but I still get an invalid credentials error. "
        "I need to access my account today to check an important order."
    ),
    summary=(
        "User is unable to log in after password reset "
        "due to invalid credentials error."
    ),
    category="Account",
    priority="High",
    knowledge_entries=[
        {
            "id": "KB-ACC-001",
            "title": "帳號登入與密碼重設",
            "content": (
                "請確認客戶使用正確的登入信箱。"
                "若已重設密碼仍無法登入，請確認是否收到重設信，"
                "並檢查垃圾郵件匣。"
            ),
        },
        {
            "id": "KB-ACC-002",
            "title": "Enterprise Login Troubleshooting",
            "content": (
                "If login problems continue after password reset, "
                "check account status, authentication method, "
                "and enterprise SSO configuration where applicable."
            ),
        },
    ],
)

print(reply)