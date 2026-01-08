import os
import requests
import gradio as gr

# ---------- GROQ SETUP ----------
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY not found")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def groq_reply(messages):
    payload = {
        "model": "llama-3.1-8b-instant",
        "messages": messages,
        "temperature": 0.8,
        "max_tokens": 500
    }
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    res = requests.post(GROQ_URL, json=payload, headers=headers)
    res.raise_for_status()
    return res.json()["choices"][0]["message"]["content"]


# ---------- CHATBOT FUNCTION ----------
def moodmate_chat(user_msg, history):
    if history is None:
        history = []

    messages = [
        {
            "role": "system",
            "content": "You are MoodMate, a friendly emotional support chatbot."
        }
    ]

    for msg in history:
        messages.append(msg)

    messages.append({"role": "user", "content": user_msg})
    reply = groq_reply(messages)

    history.append({"role": "user", "content": user_msg})
    history.append({"role": "assistant", "content": reply})

    return history, history


# ---------- LOGIN FUNCTION ----------
def login(username, email, password):
    if not username or not email or not password:
        return (
            gr.update(visible=True),
            gr.update(visible=False),
            "❌ Please fill all fields"
        )

    if "@" not in email:
        return (
            gr.update(visible=True),
            gr.update(visible=False),
            "❌ Invalid email address"
        )

    return (
        gr.update(visible=False),
        gr.update(visible=True),
        f"✅ Welcome {username}!"
    )


# ---------- UI ----------
with gr.Blocks(
    css="""
    body {
        background: linear-gradient(to right, #667eea, #764ba2);
    }
    """
) as app:

    # LOGIN PAGE
    with gr.Column(visible=True) as login_page:
        gr.Markdown("## 🌸 Welcome to **MoodMate**")
        gr.Markdown("Your personal AI companion 💙")

        username = gr.Textbox(label="Username")
        email = gr.Textbox(label="Email ID")
        password = gr.Textbox(label="Password", type="password")

        login_btn = gr.Button("🚀 Enter MoodMate")
        login_msg = gr.Markdown()

    # CHAT PAGE
    with gr.Column(visible=False) as chat_page:
        gr.Markdown("## 🤖 MoodMate Chat")

        chatbot = gr.Chatbot()
        user_input = gr.Textbox(placeholder="Type your message...")
        chat_state = gr.State([])

        user_input.submit(
            moodmate_chat,
            inputs=[user_input, chat_state],
            outputs=[chatbot, chat_state]
        )

    login_btn.click(
        login,
        inputs=[username, email, password],
        outputs=[login_page, chat_page, login_msg]
    )

app.launch(inbrowser=True)
