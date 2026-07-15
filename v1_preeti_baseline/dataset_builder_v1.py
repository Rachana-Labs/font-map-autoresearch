import os
import tkinter as tk
from tkinter import messagebox, ttk


class DatasetBuilderUI:

    def __init__(self, root):
        self.root = root
        self.root.title("Preeti-Unicode Dataset Builder")
        self.root.geometry("650x600")

        # Set default file path to dataset.txt in the same folder
        self.file_path = os.path.join(
            os.path.dirname(__file__), "dataset.txt"
        )

        # Style configurations
        style = ttk.Style()
        style.configure("TLabel", font=("Helvetica", 11))
        style.configure("TButton", font=("Helvetica", 10, "bold"))

        # --- Top Options ---
        top_frame = ttk.Frame(root, padding="10")
        top_frame.pack(fill="x")

        ttk.Label(top_frame, text="Dataset Type:").grid(
            row=0, column=0, sticky="w", padx=5
        )
        self.type_var = tk.StringVar(value="Visible (V)")
        self.type_combo = ttk.Combobox(
            top_frame,
            textvariable=self.type_var,
            values=["Visible (V)", "Hidden (H)"],
            state="readonly",
            width=15,
        )
        self.type_combo.grid(row=0, column=1, padx=5, sticky="w")

        ttk.Label(top_frame, text="Category:").grid(
            row=0, column=2, sticky="w", padx=15
        )
        self.category_entry = ttk.Entry(top_frame, width=30)
        self.category_entry.insert(0, "standard_text")
        self.category_entry.grid(row=0, column=3, padx=5, sticky="w")

        # --- Preeti Input ---
        ttk.Label(root, text="Paste Raw Preeti Text Here:", padding="5").pack(
            anchor="w", padx=10
        )
        self.preeti_text = tk.Text(
            root, height=8, font=("Courier New", 11), wrap="word"
        )
        self.preeti_text.pack(fill="both", expand=True, padx=15, pady=5)

        # --- Unicode Input ---
        ttk.Label(root, text="Paste Unicode Text Here:", padding="5").pack(
            anchor="w", padx=10
        )
        self.unicode_text = tk.Text(
            root, height=8, font=("Arial", 11), wrap="word"
        )
        self.unicode_text.pack(fill="both", expand=True, padx=15, pady=5)

        # --- Action Buttons ---
        btn_frame = ttk.Frame(root, padding="15")
        btn_frame.pack(fill="x")

        self.add_btn = ttk.Button(
            btn_frame, text="➕ Add to Dataset", command=self.save_to_dataset
        )
        self.add_btn.pack(side="right", padx=10)

        self.count_label = ttk.Label(
            btn_frame, text=self.get_current_counts(), font=("Helvetica", 9)
        )
        self.count_label.pack(side="left", padx=10)

    def get_current_counts(self):
        """Calculates how many samples already exist in the text file."""
        if not os.path.exists(self.file_path):
            return "Dataset status: New file will be created."

        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                content = f.read()
            v_count = content.count("=== SAMPLE V_")
            h_count = content.count("=== SAMPLE H_")
            return f"Current file contains: {v_count} Visible (V), {h_count} Hidden (H) entries"
        except Exception:
            return "Dataset status: Ready"

    def save_to_dataset(self):
        preeti_val = self.preeti_text.get("1.0", tk.END).strip()
        unicode_val = self.unicode_text.get("1.0", tk.END).strip()
        category_val = self.category_entry.get().strip()

        if not preeti_val or not unicode_val:
            messagebox.showerror(
                "Error", "Both Preeti and Unicode boxes must have text!"
            )
            return

        # Determine next ID based on existing entries
        prefix = "V" if "Visible" in self.type_var.get() else "H"
        existing_content = ""
        if os.path.exists(self.file_path):
            with open(self.file_path, "r", encoding="utf-8") as f:
                existing_content = f.read()

        # Count occurrences of specific prefix to auto-increment ID number
        count = existing_content.count(f"=== SAMPLE {prefix}_") + 1
        sample_id = f"{prefix}_{count:03d}"

        # Generate the formatted block template perfectly matching our parser
        entry_template = (
            f"=== SAMPLE {sample_id} ===\n"
            f"[CATEGORY] {category_val}\n"
            f"[PREETI]\n{preeti_val}\n"
            f"[UNICODE]\n{unicode_val}\n"
            f"=== END ===\n\n"
        )

        try:
            # Append smoothly to dataset.txt
            with open(self.file_path, "a", encoding="utf-8") as f:
                f.write(entry_template)

            # Update UI state and notify success
            self.count_label.config(text=self.get_current_counts())
            self.preeti_text.delete("1.0", tk.END)
            self.unicode_text.delete("1.0", tk.END)
            self.preeti_text.focus()
            messagebox.showinfo(
                "Success", f"Successfully added entry {sample_id}!"
            )

        except Exception as e:
            messagebox.showerror("File Error", f"Could not save data: {e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = DatasetBuilderUI(root)
    root.mainloop()