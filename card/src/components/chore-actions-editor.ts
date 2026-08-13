import { LitElement, html, css } from "lit";
import { property } from "lit/decorators.js";
import type { ChoreAction } from "../types";
import { safeDefine } from "../define";

export class ChoreActionsEditor extends LitElement {
  @property({ attribute: false }) actions: ChoreAction[] = [];

  static styles = css`
    .container {
      margin: 16px 0;
    }

    .header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 12px;
    }

    .title {
      font-size: 14px;
      font-weight: 500;
    }

    .action {
      padding: 12px;
      margin-bottom: 12px;
      border: 1px solid var(--divider-color);
      border-radius: 8px;
    }

    .action-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 8px;
    }

    .action-number {
      font-weight: 500;
    }

    .field {
      margin-bottom: 12px;
    }

    .field:last-child {
      margin-bottom: 0;
    }

    .field-label {
      display: block;
      margin-bottom: 4px;
      color: var(--secondary-text-color);
      font-size: 12px;
    }

    ha-textfield,
    ha-textarea {
      display: block;
      width: 100%;
    }

    .json-error {
      margin-top: 4px;
      color: var(--error-color);
      font-size: 12px;
    }

    .add {
      width: 100%;
    }
  `;

  render() {
    return html`
      <div class="container">
        <div class="header">
          <span class="title">Actions</span>
        </div>

        ${this.actions.map(
          (action, index) => html`
            <div class="action">
              <div class="action-header">
                <span class="action-number">Action ${index + 1}</span>
                <ha-icon-button
                  title="Remove action"
                  @click=${() => this._removeAction(index)}
                >
                  <ha-icon icon="mdi:delete-outline"></ha-icon>
                </ha-icon-button>
              </div>

              <div class="field">
                <span class="field-label">Action</span>
                <ha-textfield
                  .value=${action.action}
                  @input=${(ev: Event) =>
                    this._updateAction(index, {
                      action: (ev.target as HTMLInputElement).value,
                    })}
                ></ha-textfield>
              </div>

              <div class="field">
                <span class="field-label">Target (JSON)</span>
                <ha-textarea
                  .value=${this._formatJson(action.target)}
                  @change=${(ev: Event) =>
                    this._updateJsonField(
                      index,
                      "target",
                      (ev.target as HTMLTextAreaElement).value,
                    )}
                ></ha-textarea>
              </div>

              <div class="field">
                <span class="field-label">Data (JSON)</span>
                <ha-textarea
                  .value=${this._formatJson(action.data)}
                  @change=${(ev: Event) =>
                    this._updateJsonField(
                      index,
                      "data",
                      (ev.target as HTMLTextAreaElement).value,
                    )}
                ></ha-textarea>
              </div>
            </div>
          `,
        )}

        <ha-button class="add" @click=${this._addAction}>
          <ha-icon icon="mdi:plus"></ha-icon>
          Add action
        </ha-button>
      </div>
    `;
  }

  private _addAction = () => {
    this._emitChange([
      ...this.actions,
      {
        action: "",
      },
    ]);
  };

  private _removeAction(index: number) {
    this._emitChange(this.actions.filter((_, i) => i !== index));
  }

  private _updateAction(index: number, patch: Partial<ChoreAction>) {
    const actions = this.actions.map((action, i) =>
      i === index ? { ...action, ...patch } : action,
    );

    this._emitChange(actions);
  }

  private _updateJsonField(
    index: number,
    field: "target" | "data",
    value: string,
  ) {
    const trimmed = value.trim();

    if (!trimmed) {
      this._updateAction(index, {
        [field]: undefined,
      });
      return;
    }

    try {
      const parsed = JSON.parse(trimmed);

      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Expected a JSON object");
      }

      this._updateAction(index, {
        [field]: parsed as Record<string, unknown>,
      });
    } catch {
      // Keep the previous valid value until the user enters valid JSON.
    }
  }

  private _formatJson(value?: Record<string, unknown>): string {
    return value ? JSON.stringify(value, null, 2) : "";
  }

  private _emitChange(actions: ChoreAction[]) {
    this.dispatchEvent(
      new CustomEvent("actions-changed", {
        detail: { actions },
        bubbles: true,
        composed: true,
      }),
    );
  }
}

safeDefine("chore-actions-editor", ChoreActionsEditor);