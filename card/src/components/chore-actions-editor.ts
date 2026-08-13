import { LitElement, html, css, nothing } from "lit";
import { property, state } from "lit/decorators.js";
import type { ChoreAction } from "../types";
import { safeDefine } from "../define";

export class ChoreActionsEditor extends LitElement {
  @property({ attribute: false }) actions: ChoreAction[] = [];
  @state() private _jsonErrors: Record<string, string | undefined> = {};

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

    input,
    textarea {
      box-sizing: border-box;
      display: block;
      width: 100%;
      padding: 10px 12px;
      border: 1px solid var(--divider-color);
      border-radius: 4px;
      background: var(--card-background-color);
      color: var(--primary-text-color);
      font: inherit;
    }

    textarea {
      min-height: 100px;
      resize: vertical;
      font-family: monospace;
      line-height: 1.4;
    }

    input:focus,
    textarea:focus {
      outline: none;
      border-color: var(--primary-color);
    }

    .json-error {
      margin-top: 4px;
      color: var(--error-color);
      font-size: 12px;
    }

    .add {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      width: 100%;
      padding: 10px 12px;
      border: 1px solid var(--primary-color);
      border-radius: 4px;
      background: transparent;
      color: var(--primary-color);
      font: inherit;
      cursor: pointer;
    }

    .add:hover {
      background: var(--secondary-background-color);
    }

    .remove {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 32px;
      height: 32px;
      padding: 0;
      border: 0;
      border-radius: 50%;
      background: transparent;
      color: var(--secondary-text-color);
      font-size: 20px;
      cursor: pointer;
    }

    .remove:hover {
      background: var(--secondary-background-color);
      color: var(--error-color);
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
                <button
                  class="remove"
                  type="button"
                  title="Remove action"
                  aria-label="Remove action"
                  @click=${() => this._removeAction(index)}
                >
                  ×
                </button>
              </div>

              <div class="field">
                <span class="field-label">Action</span>
                <input
                  type="text"
                  .value=${action.action}
                  @input=${(ev: Event) =>
                    this._updateAction(index, {
                      action: (ev.target as HTMLInputElement).value,
                    })}
                />
              </div>

              <div class="field">
                <span class="field-label">Target (JSON)</span>
                <textarea
                  .value=${this._formatJson(action.target)}
                  @change=${(ev: Event) =>
                    this._updateJsonField(
                      index,
                      "target",
                      (ev.target as HTMLTextAreaElement).value,
                    )}
                ></textarea>
                ${this._jsonErrors[`${index}.target`]
                  ? html`<div class="json-error">${this._jsonErrors[`${index}.target`]}</div>`
                  : nothing}
              </div>

              <div class="field">
                <span class="field-label">Data (JSON)</span>
                <textarea
                  .value=${this._formatJson(action.data)}
                  @change=${(ev: Event) =>
                    this._updateJsonField(
                      index,
                      "data",
                      (ev.target as HTMLTextAreaElement).value,
                    )}
                ></textarea>
                ${this._jsonErrors[`${index}.data`]
                  ? html`<div class="json-error">${this._jsonErrors[`${index}.data`]}</div>`
                  : nothing}
              </div>
            </div>
          `,
        )}

        <button
          class="add"
          type="button"
          @click=${this._addAction}
        >
          +
          Add action
        </button>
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
      const actions = this.actions.filter((_, i) => i !== index);

      const jsonErrors = Object.fromEntries(
        Object.entries(this._jsonErrors)
          .filter(([key]) => !key.startsWith(`${index}.`))
          .map(([key, value]) => {
            const [oldIndex, field] = key.split(".");
            const numericIndex = Number(oldIndex);
            const newIndex = numericIndex > index ? numericIndex - 1 : numericIndex;

            return [`${newIndex}.${field}`, value];
          }),
      );

      this._jsonErrors = jsonErrors;
      this._emitChange(actions);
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
      const key = `${index}.${field}`;
      const trimmed = value.trim();

      if (!trimmed) {
        this._setJsonError(key, undefined);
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

        this._setJsonError(key, undefined);
        this._updateAction(index, {
          [field]: parsed as Record<string, unknown>,
        });
      } catch {
        this._setJsonError(key, "Invalid JSON object.");
      }
    }

  private _setJsonError(key: string, error?: string) {
    this._jsonErrors = {
      ...this._jsonErrors,
      [key]: error,
    };

    this._emitValidation();
  }

  private _emitValidation() {
    const hasErrors = Object.values(this._jsonErrors).some(Boolean);

    this.dispatchEvent(
      new CustomEvent("actions-validation-changed", {
        detail: { valid: !hasErrors },
        bubbles: true,
        composed: true,
      }),
    );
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