# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   }
# META }

# CELL ********************

import re
import traceback

from IPython.display import HTML, display
import ipywidgets as widgets
import pandas as pd
import sempy.fabric as fabric


# ==============================================================================
# MINIMAL HELPERS REQUIRED BY THE UI
# ==============================================================================
def is_blank(val):
    if pd.isna(val):
        return True
    return str(val).strip().lower() in ("", "nan", "none", "<na>", "nat")


def query_dax_view(model_name, workspace_name, dax_string):
    df = fabric.evaluate_dax(
        dataset=model_name,
        workspace=workspace_name,
        dax_string=dax_string,
    )
    if not df.empty:
        df.columns = [
            re.sub(r"^\[(.*)\]$", r"\1", str(c).split("[")[-1].rstrip("]")).strip()
            for c in df.columns
        ]
    return df


# ==============================================================================
# INTERACTIVE UI (WORKSPACE -> MODEL -> MEASURE TABLE)
# ==============================================================================
LAKEHOUSE_NAME = "Documentation_Lakehouse"
df_workspaces = fabric.list_workspaces()

if df_workspaces.empty:
    display(
        HTML(
            "<div style='color:#c0392b; font-weight:bold;'>"
            "No accessible Microsoft Fabric workspaces were found.</div>"
        )
    )
else:
    df_workspaces = df_workspaces.sort_values("Name").reset_index(drop=True)
    current_models = {"df": None, "name_col": None, "id_col": None}

    header = widgets.HTML(
        f"<h3 style='margin-bottom:4px;'>End-to-End Semantic Model Guide Generator</h3>"
        f"<p style='color:#555; margin-top:0; margin-bottom:8px;'>"
        f"Found <b>{len(df_workspaces)}</b> accessible workspace(s). "
        f"Select a Workspace, Semantic Model &amp; Measure Table below, then click "
        f"<b>Generate End-to-End Guide</b>.</p>"
        f"<p style='color:#666; font-size:12px; margin-top:0; margin-bottom:10px;'>"
        f"<b>Lakehouse:</b> {LAKEHOUSE_NAME} &nbsp;|&nbsp; "
        f"<b>Format:</b> Styled Word (.docx)</p>"
    )

    ws_options = [("-- Select a workspace --", None)] + [
        (row["Name"], row["Id"]) for _, row in df_workspaces.iterrows()
    ]
    ws_dropdown = widgets.Dropdown(
        options=ws_options,
        value=None,
        description="Workspace:",
        layout=widgets.Layout(width="460px"),
    )

    model_dropdown = widgets.Dropdown(
        options=[("", None)],
        value=None,
        description="Model:",
        disabled=True,
        layout=widgets.Layout(width="460px"),
    )

    measure_table_dropdown = widgets.Dropdown(
        options=[("", None)],
        value=None,
        description="Measure Table:",
        disabled=True,
        layout=widgets.Layout(width="460px"),
        style={"description_width": "100px"},
    )

    ai_checkbox = widgets.Checkbox(
        value=True,
        description="Use AI Narrative (1 compact call; uses Groq/Gemini keys if loaded)",
        indent=False,
        layout=widgets.Layout(width="460px"),
    )

    generate_btn = widgets.Button(
        description="Generate End-to-End Guide",
        button_style="success",
        icon="file-word-o",
        disabled=True,
        layout=widgets.Layout(width="240px"),
    )

    status_html = widgets.HTML(value="")
    log_output = widgets.Output()

    def reset_measure_table_dropdown(options=None, value=None, disabled=True):
        if options is None:
            options = [("", None)]
        measure_table_dropdown.options = options
        measure_table_dropdown.value = value
        measure_table_dropdown.disabled = disabled

    def reset_model_dropdown(options=None, disabled=True):
        if options is None:
            options = [("", None)]
        model_dropdown.unobserve(on_model_change, names="value")
        model_dropdown.options = options
        model_dropdown.value = None
        model_dropdown.disabled = disabled
        model_dropdown.observe(on_model_change, names="value")
        reset_measure_table_dropdown([("", None)], value=None, disabled=True)
        generate_btn.disabled = True

    def load_models(ws_id):
        status_html.value = ""
        if ws_id is None:
            current_models["df"] = None
            reset_model_dropdown([("", None)], disabled=True)
            return

        status_html.value = (
            "<div style='color:#555; font-size:13px; margin-top:6px;'>"
            "Loading semantic models...</div>"
        )
        try:
            df_models = fabric.list_datasets(workspace=ws_id)
        except Exception as e:
            current_models["df"] = None
            reset_model_dropdown([("", None)], disabled=True)
            status_html.value = (
                f"<div style='color:#c0392b; font-size:13px; margin-top:6px;'>"
                f"Could not load semantic models: {e}</div>"
            )
            return

        if df_models.empty:
            current_models["df"] = None
            reset_model_dropdown([("No semantic models found", None)], disabled=True)
            status_html.value = (
                "<div style='color:#b7950b; font-size:13px; margin-top:6px;'>"
                "No semantic models found in this workspace.</div>"
            )
            return

        name_col = "Dataset Name" if "Dataset Name" in df_models.columns else "Name"
        id_col = "Dataset ID" if "Dataset ID" in df_models.columns else "Id"
        df_models = df_models.sort_values(name_col).reset_index(drop=True)

        current_models["df"] = df_models
        current_models["name_col"] = name_col
        current_models["id_col"] = id_col

        model_options = [("-- Select a model --", None)] + [
            (row[name_col], row[id_col]) for _, row in df_models.iterrows()
        ]
        reset_model_dropdown(model_options, disabled=False)
        status_html.value = ""

    def load_measure_tables(ws_id, model_id):
        status_html.value = ""
        df_models = current_models["df"]
        if ws_id is None or model_id is None or df_models is None:
            reset_measure_table_dropdown([("", None)], value=None, disabled=True)
            generate_btn.disabled = True
            return

        ws_row = df_workspaces[df_workspaces["Id"] == ws_id].iloc[0]
        model_row = df_models[df_models[current_models["id_col"]] == model_id].iloc[0]
        target_ws_name = ws_row["Name"]
        target_model_name = model_row[current_models["name_col"]]

        status_html.value = (
            "<div style='color:#555; font-size:13px; margin-top:6px;'>"
            "Loading measure tables...</div>"
        )
        try:
            df_measures = query_dax_view(
                target_model_name, target_ws_name, "EVALUATE INFO.VIEW.MEASURES()"
            )
        except Exception as e:
            reset_measure_table_dropdown(
                [("Could not load measure tables", "")], value="", disabled=True
            )
            generate_btn.disabled = False
            status_html.value = (
                f"<div style='color:#c0392b; font-size:13px; margin-top:6px;'>"
                f"Could not load measure tables: {e}</div>"
            )
            return

        if df_measures.empty or "Table" not in df_measures.columns:
            reset_measure_table_dropdown(
                [("No measure tables found", "")], value="", disabled=True
            )
            generate_btn.disabled = False
            status_html.value = (
                "<div style='color:#b7950b; font-size:13px; margin-top:6px;'>"
                "No measure tables found in this model.</div>"
            )
            return

        measure_tables = sorted(
            {str(t).strip() for t in df_measures["Table"].dropna() if not is_blank(t)},
            key=lambda x: x.casefold(),
        )
        if not measure_tables:
            reset_measure_table_dropdown(
                [("No measure tables found", "")], value="", disabled=True
            )
            generate_btn.disabled = False
            return

        options = [(t, t) for t in measure_tables] + [("-- All measure tables --", "")]
        reset_measure_table_dropdown(options, value=measure_tables[0], disabled=False)
        generate_btn.disabled = False
        status_html.value = ""

    def on_workspace_change(change):
        if change["type"] == "change" and change["name"] == "value":
            load_models(change["new"])

    def on_model_change(change):
        if change["type"] == "change" and change["name"] == "value":
            load_measure_tables(ws_dropdown.value, change["new"])

    def on_generate_click(_):
        ws_id = ws_dropdown.value
        model_id = model_dropdown.value
        df_models = current_models["df"]
        if ws_id is None or model_id is None or df_models is None:
            return

        ws_row = df_workspaces[df_workspaces["Id"] == ws_id].iloc[0]
        model_row = df_models[df_models[current_models["id_col"]] == model_id].iloc[0]
        target_ws_name = ws_row["Name"]
        target_model_name = model_row[current_models["name_col"]]
        selected_measure_table = (
            "" if measure_table_dropdown.value is None else measure_table_dropdown.value
        )

        generate_btn.disabled = True
        ws_dropdown.disabled = True
        model_dropdown.disabled = True
        measure_table_dropdown.disabled = True
        ai_checkbox.disabled = True
        status_html.value = (
            f"<div style='border:1px solid #3498db; background:#eef6fc; padding:10px 14px; "
            f"border-radius:6px; margin-top:8px; color:#1b4f72;'>"
            f"<b>Running...</b> Selected <b>{target_model_name}</b> in "
            f"<b>{target_ws_name}</b>. Check live logs below.</div>"
        )

        log_output.clear_output()
        try:
            with log_output:
                print(f"Workspace     : {target_ws_name}")
                print(f"Model         : {target_model_name}")
                print(f"Measure Table : {selected_measure_table or 'ALL'}")
                print(f"Use AI        : {ai_checkbox.value}")

                # Plug in your pipeline call here:
                # stats = run_end_to_end_guide_pipeline(
                #     target_ws_name,
                #     target_model_name,
                #     target_measure_table=selected_measure_table,
                #     use_ai_narrative=ai_checkbox.value,
                # )

            status_html.value = (
                f"<div style='border:1px solid #2ecc71; background:#f2fbf6; padding:12px 16px; "
                f"border-radius:6px; margin-top:8px; color:#1e8449;'>"
                f"<b>&#10004; Selection Confirmed</b> — <b>{target_model_name}</b> "
                f"({target_ws_name}) | Measure Table: <code>{selected_measure_table or 'ALL'}</code>"
                f"</div>"
            )
        except Exception as exc:
            with log_output:
                traceback.print_exc()
            status_html.value = (
                f"<div style='border:1px solid #e74c3c; background:#fdf2f2; padding:10px 14px; "
                f"border-radius:6px; margin-top:8px; color:#922b21;'>"
                f"<b>Failed:</b> {exc}</div>"
            )
        finally:
            ws_dropdown.disabled = False
            model_dropdown.disabled = False
            measure_table_dropdown.disabled = (
                model_dropdown.value is None or len(measure_table_dropdown.options) <= 1
            )
            ai_checkbox.disabled = False
            generate_btn.disabled = (
                ws_dropdown.value is None or model_dropdown.value is None
            )

    ws_dropdown.observe(on_workspace_change, names="value")
    model_dropdown.observe(on_model_change, names="value")
    generate_btn.on_click(on_generate_click)

    ui = widgets.VBox(
        [
            header,
            ws_dropdown,
            model_dropdown,
            widgets.HBox([measure_table_dropdown, generate_btn]),
            ai_checkbox,
            status_html,
            log_output,
        ]
    )
    display(ui)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
