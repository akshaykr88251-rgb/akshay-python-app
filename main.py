from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.button import Button
from kivy.uix.scrollview import ScrollView
import json, os, urllib.request, urllib.parse

FILE = "settings.json"

def load():
    if os.path.exists(FILE):
        with open(FILE) as f:
            return json.load(f)
    return {}

def save(data):
    with open(FILE, "w") as f:
        json.dump(data, f)

class MyAI(App):
    def build(self):
        self.data = load()
        main = BoxLayout(orientation="vertical", padding=10, spacing=8)
        main.add_widget(Label(text="Mera AI Dost", font_size=30, size_hint_y=None, height=45))

        self.fields = {}
        items = [
            ("gemini", "Gemini API Key"),
            ("search_key", "Google Search API Key"),
            ("cx", "Search Engine ID"),
            ("start", "Search shuru time (jaise 07:00)"),
            ("stop", "Search band time (jaise 22:00)"),
            ("limit", "Roz kitna search (jaise 20)"),
            ("learn", "Offline seekhne ka time (jaise 23:00)"),
        ]
        for key, hint in items:
            t = TextInput(hint_text=hint, text=self.data.get(key, ""), multiline=False, size_hint_y=None, height=42)
            self.fields[key] = t
            main.add_widget(t)

        btn = Button(text="Setting Save Karo", size_hint_y=None, height=50)
        btn.bind(on_press=self.save_setting)
        main.add_widget(btn)

        self.chat = Label(text="AI: Setting bhar ke save karo, phir sawal puchho.\n", valign="top", halign="left")
        self.chat.bind(texture_size=self.chat.setter("size"))
        scroll = ScrollView()
        scroll.add_widget(self.chat)
        main.add_widget(scroll)

        bottom = BoxLayout(size_hint_y=None, height=55, spacing=8)
        self.input = TextInput(hint_text="Sawal likho...", multiline=False)
        send = Button(text="Bhejo", size_hint_x=None, width=90)
        send.bind(on_press=self.ask)
        bottom.add_widget(self.input)
        bottom.add_widget(send)
        main.add_widget(bottom)
        return main

    def save_setting(self, x):
        for k, t in self.fields.items():
            self.data[k] = t.text.strip()
        save(self.data)
        self.chat.text += "\nAI: Setting save ho gayi.\n"

    def google_search(self, q):
        key = self.data.get("search_key", "")
        cx = self.data.get("cx", "")
        if not key or not cx:
            return ""
        url = "https://www.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(
            {"key": key, "cx": cx, "q": q, "num": 3})
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                data = json.loads(r.read().decode())
            out = ""
            for item in data.get("items", []):
                out += item.get("title", "") + ": " + item.get("snippet", "") + "\n"
            return out
        except Exception as e:
            return "Search error: " + str(e)

    def gemini(self, prompt):
        key = self.data.get("gemini", "")
        if not key:
            return "Gemini API Key nahi daali hai."
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key=" + key
        body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = json.loads(r.read().decode())
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as e:
            return "Gemini error: " + str(e)

    def ask(self, x):
        q = self.input.text.strip()
        if not q:
            return
        self.input.text = ""
        self.chat.text += "\nTum: " + q + "\n"
        result = self.google_search(q)
        prompt = ("Tum Akshay ke dost jaise AI ho. Hindi me asaan jawab do.\n"
                  "Sawal: " + q + "\nGoogle se mila:\n" + result)
        self.chat.text += "AI: " + self.gemini(prompt) + "\n"

if __name__ == "__main__":
    MyAI().run()