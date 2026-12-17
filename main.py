# -*- coding: utf-8 -*-
import ast
import base64
import glob
import importlib.abc
import importlib.util
import io
import json
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import time
import types
import flet as ft

UI_CONFIG = {
    "APP_TITLE": "منظومة غرفة طوارئ الإسكندرية - الشامل",
    "APP_SUBTITLE": "إدارة وتشغيل تقارير ومخزون محطات الإسكندرية",
    "BG_COLOR": "#1E1E1E",
    "CARD_BG": "#252526",
    "LOG_BG": "#121212",
    "TEXT_PRIMARY": "#D9D9D9",
    "TEXT_MUTED": "#A6A6A6",
    "BATCH_BTN_COLOR": "#1F8A70",
    "CLEAR_BTN_COLOR": "#595959",
    "STOP_BTN_COLOR": "#C0392B",
    "SHAMEL_BTN_COLOR": "#15803D",
    "FLEET_BTN_COLOR": "#1E3A8A",
    "DEFAULT_BTN_COLOR": "#2D3748",
    "GRID_COLUMNS": 2,
    "HIDE_SCRIPTS": [
        "shamel_utils.py",
        "برنامج غرفة الطوارئ.py",
        "تطبيق_غرفة_الطوارئ_PWA_سريع.py",
        "تطبيق_غرفة_الطوارئ_PWA_2.py",
        "تطبيق_غرفة_الطوارئ_PWA.py",
        "تحديث_التطبيق.py",
    ],
}

DEFAULT_TASKS_15 = [
    {"num": 1, "title": "البيان الشامل + المشاكل", "color": "#1E40AF", "script": "الكود الشامل المستخدم للشغل_3.py"},
    {"num": 2, "title": "تقرير التسليمات (الدليفري)", "color": "#0369A1", "script": "دليفرى تسليمات.py"},
    {"num": 3, "title": "المخزون حسب الساعة", "color": "#0284C7", "script": "حسب الساعة منتجات.py"},
    {"num": 4, "title": "غير المتصلة (OFF LINE)", "color": "#C2410C", "script": "off line_2.py"},
    {"num": 5, "title": "ضم شيتات الشامل (مجمع)", "color": "#15803D", "script": "ضم الشيتات الثلاثة بدون الخانات الزيادة .py"},
    {"num": 6, "title": "خطوط السير للطباعة (gps)", "color": "#1D4ED8", "script": "gps_2.py"},
    {"num": 7, "title": "مقاسات أقل من 15% بالتيكت", "color": "#B45309", "script": "شيت ١٥ بالتيكت.py"},
    {"num": 8, "title": "ضم شيتات الوزارة (٢٠٢٦)", "color": "#4D7C0F", "script": "تجميع شيتات الوزارة .py"},
    {"num": 9, "title": "حصر نقلات سائقي المقاول", "color": "#166534", "script": "تجميع اسماء سائقى المقاول بالايام.py"},
    {"num": 10, "title": "حصر أيام سائقي الشركة", "color": "#14532D", "script": "تجميع اسماء الساىقين الشركة بعدد الايام.py"},
    {"num": 11, "title": "مخالفات السرعة للمقاول", "color": "#991B1B", "script": "كود  ملف السرعة للمقاول الشهرية البيور يتحول لمخالفات شهرية.py"},
    {"num": 12, "title": "مخالفات السرعة للشركة", "color": "#B91C1C", "script": "مخالفات شهرية الشركة.py"},
    {"num": 13, "title": "مقارنة الاستلامات", "color": "#6B21A8", "script": "مقارنة اخر نهائى بالتفاصيل الرصد.py"},
    {"num": 14, "title": "مقارنة المشاكل", "color": "#7C2D12", "script": "شيت مقارنة المشاكل يدوى وبايثون.py"},
    {"num": 15, "title": "رصيد حسب الساعة / آخر رصيد", "color": "#0891B2", "script": "رصيد حسب الساعة بالتاريخ والوقت.py"},
]

BUNDLED_SCRIPTS = {}
BUNDLED_TEMPLATES = {}
HIDE_SCRIPTS = set(UI_CONFIG["HIDE_SCRIPTS"])


class ScriptExit(Exception):
  pass


class MemoryScriptLoader(importlib.abc.MetaPathFinder, importlib.abc.Loader):

  def __init__(self, scripts_map):
    self.scripts_map = scripts_map
    self.mod_names = {
        os.path.splitext(fn)[0]: fn for fn in scripts_map if fn.endswith(".py")
    }

  def find_spec(self, fullname, path, target=None):
    if fullname in self.mod_names:
      return importlib.util.spec_from_loader(fullname, self)
    return None

  def create_module(self, spec):
    return None

  def exec_module(self, module):
    fn = self.mod_names.get(module.__name__)
    if not fn:
      return
    src = self.scripts_map[fn]
    module.__file__ = os.path.join(os.getcwd(), fn)
    code_obj = compile(src, module.__file__, "exec")
    exec(code_obj, module.__dict__)


def _norm_fname(name):
  return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def _detect_shamel_dir():
  for d in (
      "/storage/emulated/0/Download/الشامل",
      "/storage/emulated/0/Downloads/الشامل",
      r"C:\Users\ATG\Downloads\الشامل",
      os.path.join(os.path.expanduser("~"), "Downloads", "الشامل"),
      os.path.join(os.path.expanduser("~"), "Download", "الشامل"),
  ):
    if os.path.isdir(d):
      return d
  return os.getcwd()


def _load_scripts_and_templates(shamel_dir):
  scripts_map = {}
  templates_b64 = {}
  if os.path.isdir(shamel_dir):
    for r, dirs, files in os.walk(shamel_dir):
      dirs[:] = [d for d in dirs if d != "FleetViolationsAPK" and not d.startswith(".")]
      for fn in sorted(files):
        if fn.startswith("~$"):
          continue
        fp = os.path.join(r, fn)
        if fn.endswith(".py"):
          try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f_py:
              scripts_map[fn] = f_py.read()
          except Exception:
            pass
        elif (
            fn.endswith(".xlsx")
            and ("فارغ" in fn or "بلاغ" in fn or "template" in fn.lower())
            and os.path.getsize(fp) < 3 * 1024 * 1024
        ):
          try:
            with open(fp, "rb") as f_xl:
              templates_b64[fn] = base64.b64encode(f_xl.read()).decode("ascii")
          except Exception:
            pass
  return scripts_map, templates_b64


def _resolve_script_key(desired_name, available_keys, title_hint=""):
  if not desired_name:
    return None
  avail_norm = {_norm_fname(k): k for k in available_keys}
  dn_norm = _norm_fname(desired_name)
  if dn_norm in avail_norm:
    return avail_norm[dn_norm]
  for k in sorted(available_keys):
    kn = _norm_fname(k)
    if kn == dn_norm or kn.replace(" ", "") == dn_norm.replace(" ", ""):
      return k
  if "رصيد حسب الساعة" in title_hint or "آخر رصيد" in title_hint:
    for k in sorted(available_keys):
      if "رصيد" in k or "الارصدة" in k or "ارصدة" in k:
        return k
  elif "المخزون حسب الساعة" in title_hint:
    for k in sorted(available_keys):
      if "حسب الساعة" in k and "رصيد" not in k and "الارصدة" not in k:
        return k
  return None


def _build_tasks_15(scripts_map):
  tasks = [dict(x) for x in DEFAULT_TASKS_15]
  for cand in (
      "تطبيق_غرفة_الطوارئ_PWA_سريع.py",
      "تطبيق_غرفة_الطوارئ_PWA_2.py",
      "تطبيق_غرفة_الطوارئ_PWA.py",
      "برنامج غرفة الطوارئ.py",
  ):
    if cand in scripts_map:
      try:
        for node in ast.parse(scripts_map[cand]).body:
          if isinstance(node, ast.Assign) and any(
              isinstance(t, ast.Name) and t.id == "TASKS" for t in node.targets
          ):
            raw_t = ast.literal_eval(node.value)
            if isinstance(raw_t, list):
              for idx, item in enumerate(raw_t, 1):
                if isinstance(item, dict) and 1 <= idx <= 15:
                  c_val = str(item.get("color") or "").strip()
                  if c_val.startswith("#"):
                    tasks[idx - 1]["color"] = c_val
      except Exception:
        pass
      break

  for t in tasks:
    resolved = _resolve_script_key(t["script"], scripts_map.keys(), t["title"])
    t["script"] = resolved or t["script"]
  return tasks


def main(page: ft.Page):
  page.title = UI_CONFIG["APP_TITLE"]
  page.bgcolor = UI_CONFIG["BG_COLOR"]
  page.scroll = ft.ScrollMode.AUTO

  shamel_dir = _detect_shamel_dir()
  loaded_scripts, loaded_templates = _load_scripts_and_templates(shamel_dir)
  BUNDLED_SCRIPTS.clear()
  BUNDLED_SCRIPTS.update(loaded_scripts)
  BUNDLED_TEMPLATES.clear()
  BUNDLED_TEMPLATES.update(loaded_templates)

  GRID_TASKS = _build_tasks_15(BUNDLED_SCRIPTS)

  stop_event = threading.Event()
  is_running_flag = [False]
  input_queue = queue.Queue()
  waiting_for_input = [False]

  dir_lbl = ft.Text(f"مجلد الشامل: {shamel_dir}", size=11, color=UI_CONFIG["TEXT_MUTED"])
  file_lbl = ft.Text("الأكواد المتاحة: " + str(len(BUNDLED_SCRIPTS)), size=11, color=UI_CONFIG["TEXT_MUTED"])
  perm_banner = ft.Container(visible=False)
  status_lbl = ft.Text("جاهز", size=12, weight=ft.FontWeight.BOLD, color="#38BDF8")
  prompt_lbl = ft.Text("", size=12, weight=ft.FontWeight.BOLD, color="#FBBF24", visible=False)
  quick_files_col = ft.Column(spacing=4, visible=False)
  prog = ft.ProgressBar(visible=False, color="#22C55E", bgcolor="#334155")

  log_box = ft.TextField(
      value=f"مجلد الشامل: {shamel_dir}\nجاهز للتشغيل (15 زرار + زر تشغيل أول 6 مع بعض).\n",
      multiline=True,
      read_only=True,
      min_lines=10,
      max_lines=16,
      bgcolor=UI_CONFIG["LOG_BG"],
      color=UI_CONFIG["TEXT_PRIMARY"],
      border_color="#334155",
      text_size=12,
  )

  txt_input = ft.TextField(
      hint_text="أدخل القيمة المطلوبة ثم اضغط إرسال...",
      expand=True,
      bgcolor="#0B1220",
      color="#FFFFFF",
      border_color="#475569",
      text_size=12,
  )

  def append_log(msg):
    log_box.value = (log_box.value or "") + str(msg)
    try:
      page.update()
    except Exception:
      pass

  def clear_log(e=None):
    log_box.value = ""
    try:
      page.update()
    except Exception:
      pass

  def request_stop(e=None):
    stop_event.set()
    waiting_for_input[0] = False
    while not input_queue.empty():
      try:
        input_queue.get_nowait()
      except queue.Empty:
        break
    try:
      input_queue.put_nowait(ScriptExit())
    except Exception:
      pass
    status_lbl.value = "جاري الإيقاف..."
    status_lbl.color = "#EF4444"
    try:
      page.update()
    except Exception:
      pass

  def submit_user_input(val):
    if waiting_for_input[0]:
      waiting_for_input[0] = False
      prompt_lbl.visible = False
      quick_files_col.visible = False
      input_queue.put(str(val))
      try:
        page.update()
      except Exception:
        pass

  btn_send = ft.ElevatedButton(
      "إرسال",
      bgcolor="#2563EB",
      color="#FFFFFF",
      on_click=lambda _: submit_user_input(txt_input.value or ""),
  )
  input_row = ft.Row(spacing=6, controls=[txt_input, btn_send], visible=False)

  def on_dir_picked(e: ft.FilePickerResultEvent):
    nonlocal shamel_dir
    if e.path and os.path.isdir(e.path):
      shamel_dir = e.path
      s_map, t_map = _load_scripts_and_templates(shamel_dir)
      BUNDLED_SCRIPTS.clear()
      BUNDLED_SCRIPTS.update(s_map)
      BUNDLED_TEMPLATES.clear()
      BUNDLED_TEMPLATES.update(t_map)
      dir_lbl.value = f"مجلد الشامل: {shamel_dir}"
      file_lbl.value = f"الأكواد المتاحة: {len(BUNDLED_SCRIPTS)}"
      append_log(f"تم تحديث مجلد الشامل إلى: {shamel_dir}\n")
      page.update()

  def on_file_picked(e: ft.FilePickerResultEvent):
    if e.files:
      names = ", ".join(f.name for f in e.files)
      file_lbl.value = f"الملفات المختارة: {names}"
      append_log(f"تم اختيار ملف: {names}\n")
      page.update()

  dir_picker = ft.FilePicker(on_result=on_dir_picked)
  file_picker = ft.FilePicker(on_result=on_file_picked)
  page.overlay.extend([dir_picker, file_picker])

  def save_log_file(e=None):
    out_p = os.path.join(shamel_dir, f"سجل_التشغيل_{time.strftime('%Y%m%d_%H%M%S')}.txt")
    with open(out_p, "w", encoding="utf-8") as fp:
      fp.write(log_box.value or "")
    append_log(f"تم حفظ السجل في: {out_p}\n")

  save_btn = ft.ElevatedButton(
      "حفظ السجل",
      bgcolor="#334155",
      color="#FFFFFF",
      height=36,
      on_click=save_log_file,
  )

  def _execute_in_thread(script_names, run_label, force_latest_balance=False):
    is_running_flag[0] = True
    stop_event.clear()
    prog.visible = True
    status_lbl.value = f"جاري التنفيذ: {run_label}"
    status_lbl.color = "#F59E0B"
    try:
      page.update()
    except Exception:
      pass

    prev_cwd = os.getcwd()
    loader = MemoryScriptLoader(BUNDLED_SCRIPTS)
    if loader not in sys.meta_path:
      sys.meta_path.insert(0, loader)

    orig_input = __builtins__.get("input", input) if isinstance(__builtins__, dict) else getattr(__builtins__, "input", input)

    def gui_input(prompt_txt=""):
      if stop_event.is_set():
        raise ScriptExit()
      prompt_lbl.value = str(prompt_txt or "أدخل القيمة:")
      prompt_lbl.visible = True
      input_row.visible = True
      waiting_for_input[0] = True
      try:
        page.update()
      except Exception:
        pass
      ans = input_queue.get()
      input_row.visible = False
      if isinstance(ans, ScriptExit) or stop_event.is_set():
        raise ScriptExit()
      return ans

    class LogStream(io.TextIOBase):
      def write(self, s):
        if s:
          append_log(s)
        return len(s or "")
      def flush(self):
        pass

    orig_stdout, orig_stderr, orig_argv = sys.stdout, sys.stderr, list(sys.argv)
    all_ok = True

    try:
      if os.path.isdir(shamel_dir):
        os.chdir(shamel_dir)
      for t_name, t_b64 in BUNDLED_TEMPLATES.items():
        tpl_p = os.path.join(os.getcwd(), t_name)
        if not os.path.exists(tpl_p):
          with open(tpl_p, "wb") as tf:
            tf.write(base64.b64decode(t_b64))

      sys.stdout = LogStream()
      sys.stderr = LogStream()
      if isinstance(__builtins__, dict):
        __builtins__["input"] = gui_input
      else:
        setattr(__builtins__, "input", gui_input)

      for sname in script_names:
        if stop_event.is_set():
          all_ok = False
          break
        matched_key = _resolve_script_key(sname, BUNDLED_SCRIPTS.keys(), run_label)
        if not matched_key:
          append_log(f"تعذر العثور على الكود: {sname}\n")
          all_ok = False
          continue

        append_log(f"\n--- تشغيل: {matched_key} ---\n")
        is_bal = ("رصيد حسب الساعة" in matched_key) or ("الارصدة" in matched_key) or ("ارصدة" in matched_key)
        sys.argv = [matched_key, "latest"] if (force_latest_balance and is_bal) else [matched_key]
        if force_latest_balance and is_bal:
          os.environ["TARGET_DATE"] = "latest"
          os.environ["TARGET_HOUR"] = "latest"

        try:
          mod_name = os.path.splitext(matched_key)[0]
          if mod_name in sys.modules:
            del sys.modules[mod_name]
          ns = {
              "__name__": "__main__",
              "__file__": os.path.join(os.getcwd(), matched_key),
              "__package__": None,
          }
          exec(compile(BUNDLED_SCRIPTS[matched_key], ns["__file__"], "exec"), ns)
          append_log(f"اكتمل: {matched_key}\n")
        except ScriptExit:
          append_log(f"تم إيقاف: {matched_key}\n")
          all_ok = False
          break
        except Exception as exc:
          append_log(f"خطأ في ({matched_key}): {exc}\n")
          all_ok = False
        finally:
          if force_latest_balance and is_bal:
            os.environ.pop("TARGET_DATE", None)
            os.environ.pop("TARGET_HOUR", None)

    finally:
      sys.stdout = orig_stdout
      sys.stderr = orig_stderr
      sys.argv = orig_argv
      if isinstance(__builtins__, dict):
        __builtins__["input"] = orig_input
      else:
        setattr(__builtins__, "input", orig_input)
      if loader in sys.meta_path:
        sys.meta_path.remove(loader)
      try:
        os.chdir(prev_cwd)
      except Exception:
        pass
      is_running_flag[0] = False
      waiting_for_input[0] = False
      prompt_lbl.visible = False
      input_row.visible = False
      prog.visible = False
      if stop_event.is_set():
        status_lbl.value = "تم الإيقاف"
        status_lbl.color = "#EF4444"
      elif all_ok:
        status_lbl.value = f"تم بنجاح: {run_label}"
        status_lbl.color = "#22C55E"
      else:
        status_lbl.value = f"انتهى مع تنبيهات: {run_label}"
        status_lbl.color = "#F59E0B"
      try:
        page.update()
      except Exception:
        pass

  def run_scripts_list(script_names, run_label, force_latest_balance=False):
    if is_running_flag[0]:
      append_log("يوجد تشغيل جارٍ حالياً، انتظر حتى ينتهي أو اضغط إيقاف.\n")
      return
    threading.Thread(
        target=_execute_in_thread,
        args=(list(script_names), run_label, force_latest_balance),
        daemon=True,
    ).start()

  grid_col = ft.Column(spacing=6)
  cols = max(1, int(UI_CONFIG["GRID_COLUMNS"]))
  for i in range(0, len(GRID_TASKS), cols):
    row_btns = []
    for t in GRID_TASKS[i : i + cols]:
      btn_lbl = f"{t['num']}. {t['title']}"
      t_num = t.get("num")
      is_bal_15 = (t_num == 15) or ("رصيد حسب الساعة" in str(t.get("title", "")))
      if is_bal_15:
        row_btns.append(
            ft.ElevatedButton(
                btn_lbl,
                bgcolor=t["color"],
                color="#FFFFFF",
                height=44,
                expand=True,
                on_click=lambda e, sn=t["script"], tl=btn_lbl: run_scripts_list(
                    [sn], f"{tl} (آخر رصيد)", force_latest_balance=True
                ),
            )
        )
      else:
        row_btns.append(
            ft.ElevatedButton(
                btn_lbl,
                bgcolor=t["color"],
                color="#FFFFFF",
                height=44,
                expand=True,
                on_click=lambda e, sn=t["script"], tl=btn_lbl: run_scripts_list([sn], tl),
            )
        )
    grid_col.controls.append(ft.Row(spacing=6, controls=row_btns))

  first_six_scripts = [
      t["script"]
      for t in GRID_TASKS
      if t.get("num") in (1, 2, 3, 4, 5, 6) and t.get("script")
  ] or [t["script"] for t in GRID_TASKS[:6] if t.get("script")]

  ctrl_row = ft.Row(
      spacing=6,
      controls=[
          ft.ElevatedButton(
              "▶ تشغيل أول 6 مع بعض (1-6)",
              bgcolor=UI_CONFIG["BATCH_BTN_COLOR"],
              color="#FFFFFF",
              height=44,
              expand=2,
              on_click=lambda _: run_scripts_list(
                  first_six_scripts, "تشغيل أول 6 أكواد مع بعض (1 إلى 6)"
              ),
          ),
          ft.ElevatedButton(
              "مسح",
              bgcolor=UI_CONFIG["CLEAR_BTN_COLOR"],
              color="#FFFFFF",
              height=44,
              expand=1,
              on_click=clear_log,
          ),
          ft.ElevatedButton(
              "إيقاف",
              bgcolor=UI_CONFIG["STOP_BTN_COLOR"],
              color="#FFFFFF",
              height=44,
              expand=1,
              on_click=request_stop,
          ),
      ],
  )

  page.add(
      ft.Container(
          padding=ft.padding.symmetric(vertical=4, horizontal=0),
          content=ft.Column(
              spacing=2,
              controls=[
                  ft.Text(
                      UI_CONFIG["APP_TITLE"],
                      size=17,
                      weight=ft.FontWeight.BOLD,
                      color=UI_CONFIG["TEXT_PRIMARY"],
                  ),
                  ft.Text(
                      UI_CONFIG["APP_SUBTITLE"],
                      size=11,
                      color=UI_CONFIG["TEXT_MUTED"],
                  ),
              ],
          ),
      ),
      perm_banner,
      ft.Container(
          bgcolor=UI_CONFIG["CARD_BG"],
          border_radius=8,
          padding=10,
          content=ft.Column(
              spacing=6,
              controls=[
                  dir_lbl,
                  file_lbl,
                  ft.Row(
                      spacing=6,
                      controls=[
                          ft.ElevatedButton(
                              "تغيير مجلد الشامل",
                              bgcolor="#3F3F46",
                              color="#FFFFFF",
                              height=36,
                              expand=True,
                              on_click=lambda _: dir_picker.get_directory_path(),
                          ),
                          ft.ElevatedButton(
                              "اختيار شيت",
                              bgcolor="#2563EB",
                              color="#FFFFFF",
                              height=36,
                              expand=True,
                              on_click=lambda _: file_picker.pick_files(
                                  allowed_extensions=["xlsx", "xls", "xlsm", "pdf"]
                              ),
                          ),
                      ],
                  ),
              ],
          ),
      ),
      ft.Text("الأزرار (1 إلى 15):", size=13, weight=ft.FontWeight.BOLD, color=UI_CONFIG["TEXT_PRIMARY"]),
      grid_col,
      ctrl_row,
      status_lbl,
      save_btn,
      prog,
      prompt_lbl,
      quick_files_col,
      input_row,
      log_box,
  )


if __name__ == "__main__":
  ft.app(target=main)