from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import (
    Browser,
    BrowserContext,
    Locator,
    Page,
    Playwright,
    Request,
    Response,
    Route,
    async_playwright,
)
from playwright.async_api import (
    Error as PlaywrightError,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeoutError,
)

from nope.ats.models import (
    FieldWriteResult,
    FormSnapshot,
    ObservedField,
    SubmissionClickObservation,
)
from nope.browser.errors import BrowserSafetyError, SubmissionTransportError
from nope.browser.interfaces import BrowserSession, NavigationGuard


@dataclass(frozen=True, slots=True)
class _VerificationDiagnostics:
    segment_count: int
    populated_count: int
    submit_enabled: bool | None
    error_text: str
    secret: str


_FORM_SNAPSHOT_SCRIPT = r"""
() => {
  const form = document.querySelector('form');
  const root = form || document.body;
  const controls = Array.from(root.querySelectorAll('input, textarea, select'));
  const seenChoiceControls = new WeakSet();
  const fields = [];

  function esc(value) { return CSS.escape(String(value)); }
  function locator(element) {
    // CSS id selectors ending in escaped whitespace are parsed inconsistently
    // by selector engines (Ashby currently emits an id of "LinkedIn "). Use
    // an exact attribute selector for whitespace-bearing ids instead.
    if (element.id) {
      return /\s/.test(element.id) ? '[id=' + JSON.stringify(element.id) + ']' :
        '#' + esc(element.id);
    }
    if (element.name) return element.tagName.toLowerCase() + '[name="' + esc(element.name) + '"]';
    const parts = [];
    let current = element;
    while (current && current !== document.documentElement) {
      if (current.id) {
        parts.unshift('#' + esc(current.id));
        break;
      }
      const siblings = Array.from(current.parentElement?.children || [])
        .filter(x => x.tagName === current.tagName);
      parts.unshift(current.tagName.toLowerCase() + ':nth-of-type(' +
        (siblings.indexOf(current) + 1) + ')');
      current = current.parentElement;
    }
    return parts.join(' > ');
  }
  function label(element) {
    if (element.id) {
      const explicit = document.querySelector('label[for="' + esc(element.id) + '"]');
      if (explicit?.textContent) return explicit.textContent.trim();
    }
    const applicationQuestion = element.closest('.application-question');
    const questionPrompt = applicationQuestion?.querySelector(':scope > label');
    if (questionPrompt?.textContent) return questionPrompt.textContent.trim();
    // Lever custom cards render the prompt as a sibling div rather than a
    // semantic label (for example repeated "Language 1" / "Language 2"
    // selects). Keep the lookup inside the nearest application question so a
    // section heading cannot contaminate adjacent controls.
    const applicationPrompt = applicationQuestion?.querySelector(
      ':scope > .application-label, :scope > div > .application-label'
    );
    if (applicationPrompt?.textContent) return applicationPrompt.textContent.trim();
    const wrapping = element.closest('label');
    if (wrapping?.textContent) return wrapping.textContent.trim();
    const fieldset = element.closest('fieldset');
    const legend = fieldset?.querySelector('legend');
    if (legend?.textContent) return legend.textContent.trim();
    return element.getAttribute('aria-label') || element.getAttribute('placeholder') ||
      element.name || element.id || 'unlabeled field';
  }
  function questionContainer(element) {
    return element.closest(
      'fieldset, [data-field-path], .application-question, ' +
      '.ashby-application-form-field-entry'
    );
  }
  function questionLabel(container, element) {
    const prompt = container?.querySelector(
      'legend, .ashby-application-form-question-title, .application-label, :scope > label'
    );
    return prompt?.textContent?.trim() || label(element);
  }
  function optionLabel(element) {
    if (element.id) {
      const explicit = document.querySelector('label[for="' + esc(element.id) + '"]');
      if (explicit?.textContent) return explicit.textContent.trim();
    }
    const wrapping = element.closest('label');
    return wrapping?.textContent?.trim() || element.value || element.name;
  }
  function help(element) {
    const describedBy = element.getAttribute('aria-describedby');
    if (describedBy) {
      const described = describedBy.split(/\s+/)
        .map(id => document.getElementById(id)?.textContent?.trim())
        .filter(Boolean).join(' ');
      if (described) return described;
    }
    const prompt = String(label(element) || '').replace(/\s+/g, ' ').trim();
    // Never climb through arbitrary ancestors: a Greenhouse section can hold
    // several adjacent custom questions, making one prompt look like another
    // field's help text. Only the nearest explicit question wrapper may supply
    // fallback context when aria-describedby did not resolve anything.
    const bounded = element.closest(
      '.field-wrapper, fieldset, [data-field-path], .application-question, ' +
      '.ashby-application-form-field-entry'
    );
    if (!bounded) return null;
    const text = String(bounded.innerText || '').replace(/\s+/g, ' ').trim();
    const controlCount = bounded.querySelectorAll('input, textarea, select').length;
    if (text.length > 2 && text.length <= 800 && text !== prompt && controlCount <= 4) {
      return text;
    }
    return null;
  }
  function visible(element) {
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      element.getClientRects().length > 0;
  }
  function duplicateValidationProxy(element) {
    return element.getAttribute('aria-hidden') === 'true' &&
      element.getAttribute('tabindex') === '-1' &&
      String(element.className || '').includes('requiredInput');
  }
  function widgetInternalControl(element) {
    return String(element.className || '').includes('iti__search-input') &&
      element.getAttribute('role') === 'combobox' &&
      String(element.getAttribute('aria-controls') || '').includes('country-listbox');
  }
  function autofillUploadControl(element) {
    return element.type === 'file' && !element.required && !element.id && !element.name &&
      Boolean(element.closest('.ashby-application-form-autofill-pane'));
  }
  function captchaTokenControl(element) {
    const name = String(element.getAttribute('name') || '');
    return ['g-recaptcha-response', 'h-captcha-response', 'cf-turnstile-response']
      .includes(name);
  }
  function requiredByContext(element) {
    if (element.required || element.getAttribute('aria-required') === 'true') return true;
    const container = questionContainer(element);
    if (!container) return false;
    const prompt = container.querySelector(
      'legend, .ashby-application-form-question-title, .application-label, :scope > label'
    );
    return Boolean(
      container.querySelector('.required, [class*="required"]') ||
      (prompt && (
        String(prompt.className || '').toLowerCase().includes('required') ||
        /(?:\*|✱)\s*$/.test(String(prompt.textContent || '').trim())
      ))
    );
  }

  function choiceGroup(element, inputType) {
    const container = questionContainer(element);
    const contained = container ?
      Array.from(container.querySelectorAll('input[type="' + inputType + '"]')) : [];
    if (contained.length > 1) return {container, controls: contained};
    if (inputType === 'radio' && element.name) {
      const named = controls.filter(candidate => candidate.type === 'radio' &&
        candidate.name === element.name);
      if (named.length) return {container, controls: named};
    }
    return {container, controls: [element]};
  }

  function ashbyYesNoButtons(element) {
    if (element.type !== 'checkbox') return [];
    const container = questionContainer(element);
    if (!container) return [];
    const buttons = Array.from(container.querySelectorAll('button'));
    const labels = buttons.map(button => String(button.textContent || '').trim().toLowerCase());
    return labels.length === 2 && labels.includes('yes') && labels.includes('no') ? buttons : [];
  }

  for (const element of controls) {
    // React Select emits an invisible required-input proxy next to the visible
    // combobox. It is validation plumbing, not a second candidate question.
    if (duplicateValidationProxy(element) || widgetInternalControl(element) ||
        autofillUploadControl(element) || captchaTokenControl(element)) continue;
    const tag = element.tagName.toLowerCase();
    const inputType = tag === 'input' ? (element.type || 'text').toLowerCase() : tag;
    if (inputType === 'submit' || inputType === 'button' || inputType === 'reset' ||
        inputType === 'image') continue;
    if (inputType === 'radio' || inputType === 'checkbox') {
      if (seenChoiceControls.has(element)) continue;
      const group = choiceGroup(element, inputType);
      if (inputType === 'radio' || group.controls.length > 1) {
        group.controls.forEach(control => seenChoiceControls.add(control));
        const key = group.container?.getAttribute('data-field-path') ||
          group.container?.id || (inputType === 'radio' ? element.name : null) ||
          questionLabel(group.container, element) || element.id;
        fields.push({
          stable_key: key, locator_key: locator(group.controls[0]),
          label: questionLabel(group.container, element), help_text: help(element), kind: inputType,
          required: group.controls.some(requiredByContext),
          visible: group.controls.some(visible), disabled: group.controls.every(x => x.disabled),
          options: group.controls.map(x => ({value: x.value, label: optionLabel(x)})),
        });
        continue;
      }
    }
    /*
     * A lone checkbox is a boolean field. Multi-option checkbox and radio
     * containers above are one application question, not one fake question per
     * option.
     */
    let kind = inputType;
    if (element.getAttribute('role') === 'combobox') kind = 'combobox';
    if (kind === 'number' || kind === 'url') kind = 'text';
    if (!['text','email','tel','textarea','select','checkbox','file','hidden'].includes(kind)) {
      if (kind !== 'combobox') kind = 'unsupported';
    }
    const singleContainer = questionContainer(element);
    const yesNoButtons = ashbyYesNoButtons(element);
    fields.push({
      stable_key: singleContainer?.getAttribute('data-field-path') ||
        element.name || element.id || label(element), locator_key: locator(element),
      label: questionLabel(singleContainer, element), help_text: help(element), kind,
      required: requiredByContext(element),
      visible: visible(element) || yesNoButtons.some(visible),
      disabled: Boolean(element.disabled) ||
        (yesNoButtons.length > 0 && yesNoButtons.every(button => button.disabled)),
      options: tag === 'select' ? Array.from(element.options).map(option => ({
        value: option.value, label: option.textContent?.trim() || option.value,
      })) : [],
    });
  }
  const iframeUrls = Array.from(document.querySelectorAll('iframe'))
    .map(frame => frame.src).filter(Boolean);
  const captchaElements = Array.from(document.querySelectorAll(
    'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="turnstile"], ' +
    'iframe[src*="newassets.hcaptcha.com"], iframe[title*="hCaptcha" i], ' +
    '.g-recaptcha, .h-captcha, .cf-turnstile, [data-sitekey], #cf-chl-widget'
  ));
  const captchaUrls = captchaElements.map(element => element.src || '').filter(Boolean);
  const captchaMarkup = captchaElements.map(
    element => String(element.outerHTML || '').slice(0, 500)
  );
  const captchaIdentity = (captchaUrls.join(' ') + ' ' + captchaMarkup.join(' ')).toLowerCase();
  const captchaProvider = captchaIdentity.includes('hcaptcha') ? 'hcaptcha' :
    captchaIdentity.includes('turnstile') || captchaIdentity.includes('cf-chl') ? 'turnstile' :
    captchaIdentity.includes('recaptcha') || captchaIdentity.includes('g-recaptcha') ? 'recaptcha' :
    (captchaElements.length ? 'unknown' : null);
  const visibleCaptcha = captchaElements.filter(visible);
  const tokenInputs = Array.from(document.querySelectorAll(
    'textarea[name="g-recaptcha-response"], textarea[name="h-captcha-response"], ' +
    'input[name="cf-turnstile-response"], input[name="g-recaptcha-response"], ' +
    'input[name="h-captcha-response"]'
  ));
  const tokenPresent = tokenInputs.some(element => String(element.value || '').trim().length > 0);
  const pageText = document.body?.innerText || '';
  const challengeText = new RegExp(
    'verify (that )?you are human|checking your browser|security check|' +
    'unusual traffic|select all (images|squares)|complete the captcha', 'i'
  ).test(pageText);
  const visibleInteractiveFrame = visibleCaptcha.some(element => {
    const src = String(element.src || '').toLowerCase();
    const title = String(element.title || '').toLowerCase();
    const rect = element.getBoundingClientRect();
    if (src.includes('size=invisible')) return false;
    return src.includes('/bframe') || src.includes('hcaptcha.com/captcha') ||
      title.includes('hcaptcha security challenge') ||
      (src.includes('recaptcha') && src.includes('/anchor') &&
        rect.width > 150 && rect.height > 40);
  });
  const interactiveRequired = !tokenPresent && (challengeText || visibleInteractiveFrame);
  const captchaState = tokenPresent ? 'token_ready' : interactiveRequired ? 'interactive_required' :
    captchaElements.length || tokenInputs.length ? 'passive_present' : 'none';
  const submitCandidates = Array.from(root.querySelectorAll(
    'button, input[type="submit"], input[type="button"]'
  )).filter(element => visible(element) && !element.disabled);
  const submit = submitCandidates.find(element =>
    element.matches(
      '#btn-submit, [data-qa="btn-submit"], .ashby-application-form-submit-button'
    )
  ) || submitCandidates.find(element => {
    const text = String(element.innerText || element.value || '').replace(/\s+/g, ' ').trim();
    return /^(submit|send) (application|resume)$/i.test(text) || /^apply$/i.test(text);
  }) || submitCandidates.find(element =>
    String(element.getAttribute('type') || '').toLowerCase() === 'submit'
  );
  return {
    final_url: window.location.href,
    form_locator: form?.id ? '#' + esc(form.id) : (form ? 'form' : 'body'),
    fields,
    page_text: pageText,
    iframe_urls: iframeUrls,
    submit_locator: submit ? locator(submit) : null,
    role_active: !(
      /(position|role|job) (is |has been )?(closed|filled|no longer available)/i.test(
        document.body?.innerText || ''
      ) || /job (you requested )?(was )?not found/i.test(document.body?.innerText || '')
    ),
    captcha_state: captchaState,
    captcha_provider: captchaProvider,
    captcha_visible: visibleCaptcha.length > 0,
    captcha_token_present: tokenPresent,
    captcha_evidence: {
      element_count: captchaElements.length,
      visible_element_count: visibleCaptcha.length,
      token_input_count: tokenInputs.length,
      challenge_text_present: challengeText,
      visible_interactive_frame: visibleInteractiveFrame,
      iframe_urls: captchaUrls.slice(0, 10),
    },
  };
}
"""


class NativePlaywrightSession(BrowserSession):
    def __init__(self, *, context: BrowserContext, page: Page) -> None:
        self._context = context
        self._page = page
        self._last_snapshot: FormSnapshot | None = None
        self._last_submission_observation: SubmissionClickObservation | None = None
        self._navigation_error: BrowserSafetyError | None = None
        self._pending_ashby_field_mutations: set[int] = set()
        self._last_ashby_field_mutation_activity = time.monotonic()
        self._ashby_field_mutations_started = 0
        self._ashby_field_mutations_succeeded = 0
        self._ashby_field_mutations_failed = 0

        def observe_request(request: Request) -> None:
            if self._is_ashby_field_mutation_request(request):
                self._pending_ashby_field_mutations.add(id(request))
                self._ashby_field_mutations_started += 1
                self._last_ashby_field_mutation_activity = time.monotonic()

        def observe_request_settled(request: Request) -> None:
            request_id = id(request)
            if request_id in self._pending_ashby_field_mutations:
                self._pending_ashby_field_mutations.remove(request_id)
                self._last_ashby_field_mutation_activity = time.monotonic()

        def observe_response(response: Response) -> None:
            if not self._is_ashby_field_mutation_request(response.request):
                return
            if 200 <= response.status < 300:
                self._ashby_field_mutations_succeeded += 1
            else:
                self._ashby_field_mutations_failed += 1

        def observe_request_failed(request: Request) -> None:
            if self._is_ashby_field_mutation_request(request):
                self._ashby_field_mutations_failed += 1
            observe_request_settled(request)

        # Ashby persists each form control asynchronously. Its submit handler
        # deliberately does nothing while any of those mutations are pending,
        # so the final click must be separated from field writes by positive
        # request quiescence rather than an arbitrary post-fill sleep.
        self._page.on("request", observe_request)
        self._page.on("response", observe_response)
        self._page.on("requestfinished", observe_request_settled)
        self._page.on("requestfailed", observe_request_failed)

    async def navigate(
        self,
        url: str,
        *,
        navigation_guard: NavigationGuard,
    ) -> str:
        async def guard_navigation(route: Route, request: Request) -> None:
            top_level = request.is_navigation_request() and request.frame == self._page.main_frame
            try:
                navigation_guard(request.url, top_level=top_level)
            except BrowserSafetyError as error:
                self._navigation_error = error
                await route.abort("blockedbyclient")
                return
            await route.continue_()

        await self._page.route("**/*", guard_navigation)
        try:
            await self._page.goto(url, wait_until="domcontentloaded")
            await self._page.wait_for_load_state("load", timeout=15_000)
            # ATS front ends commonly hydrate after DOMContentLoaded. A small,
            # bounded settle window avoids writing into server-rendered controls
            # that are about to be replaced, without requiring network-idle on
            # pages that keep analytics connections open.
            await self._page.wait_for_timeout(750)
            if re.search(r"/(application|apply)/?$", self._page.url):
                controls = self._page.locator("input, textarea, select")
                try:
                    await controls.first.wait_for(state="attached", timeout=4_000)
                    # Ashby may attach controls before React finishes applying
                    # required flags and option widgets. Inventory only after a
                    # short post-attachment settle so reopen signatures agree.
                    await self._page.wait_for_timeout(1_000)
                except PlaywrightTimeoutError:
                    # A closed or malformed form may legitimately have no
                    # controls. Preserve that empty inventory for the ledger.
                    pass
        except PlaywrightTimeoutError as error:
            if self._navigation_error is not None:
                raise self._navigation_error from error
            raise BrowserSafetyError(
                "PAGE_NOT_SETTLED",
                "page did not finish loading before form handling",
            ) from error
        except PlaywrightError as error:
            if self._navigation_error is not None:
                raise self._navigation_error from error
            raise
        return self._page.url

    async def snapshot(self) -> FormSnapshot:
        raw = await self._page.evaluate(_FORM_SNAPSHOT_SCRIPT)
        snapshot = FormSnapshot.model_validate_json(json.dumps(raw, sort_keys=True))
        self._last_snapshot = snapshot
        return snapshot

    async def write_field(
        self,
        field: ObservedField,
        value: object,
        *,
        upload_path: str | None = None,
    ) -> FieldWriteResult:
        locator = self._page.locator(field.locator_key).first
        ashby_field_write = self._is_ashby_page() and field.kind != "file"
        mutation_baseline = (
            (
                self._ashby_field_mutations_started,
                self._ashby_field_mutations_succeeded,
                self._ashby_field_mutations_failed,
            )
            if ashby_field_write
            else None
        )
        try:
            if field.kind == "file":
                if upload_path is None:
                    return FieldWriteResult(
                        accepted=False, validation_message="upload path missing"
                    )
                if "ashbyhq.com" in (urlsplit(self._page.url).hostname or "").casefold():
                    try:
                        async with self._page.expect_response(
                            self._is_ashby_file_upload_response,
                            timeout=30_000,
                        ) as response_info:
                            await locator.set_input_files(upload_path)
                        upload_response = await response_info.value
                    except PlaywrightTimeoutError:
                        return FieldWriteResult(
                            accepted=False,
                            validation_message=(
                                "Ashby file upload did not produce a tied persistence response"
                            ),
                        )
                    if not 200 <= upload_response.status < 300:
                        return FieldWriteResult(
                            accepted=False,
                            validation_message=(
                                "Ashby file upload persistence returned HTTP "
                                f"{upload_response.status}"
                            ),
                        )
                else:
                    await locator.set_input_files(upload_path)
                if not await self._file_upload_confirmed(locator, upload_path):
                    return FieldWriteResult(
                        accepted=False,
                        validation_message="file upload lacks positive filename evidence",
                    )
            elif field.kind == "select":
                selected = self._string_value(value)
                exact_option = next(
                    (
                        option
                        for option in field.options
                        if selected in {option.label, option.value}
                    ),
                    None,
                )
                if exact_option is None:
                    return FieldWriteResult(
                        accepted=False,
                        validation_message="select option is not an exact label/value match",
                    )
                await locator.select_option(value=exact_option.value)
            elif field.kind == "combobox":
                selected = self._string_value(value)
                combobox_result = await self._write_combobox(locator, selected)
                if not combobox_result.accepted:
                    return combobox_result
            elif field.kind == "radio":
                selected = self._string_value(value)
                options = await self._choice_group_controls(locator, "radio")
                if len(options) != len(field.options):
                    return FieldWriteResult(
                        accepted=False,
                        validation_message=(
                            f"radio group {field.stable_key!r} changed after mapping: "
                            f"expected {len(field.options)} controls, observed {len(options)}"
                        ),
                    )
                matched = False
                for index, observed_option in enumerate(field.options):
                    if self._combobox_match_key(selected) in {
                        self._combobox_match_key(observed_option.value),
                        self._combobox_match_key(observed_option.label),
                    }:
                        await options[index].check()
                        matched = True
                        break
                if not matched:
                    return FieldWriteResult(
                        accepted=False,
                        validation_message=(
                            f"radio group {field.stable_key!r} has no exact option "
                            f"for {selected!r}; observed "
                            f"{[option.label for option in field.options]!r}"
                        ),
                    )
            elif field.kind == "checkbox":
                if field.options and isinstance(value, str):
                    selected_key = self._combobox_option_key(value)
                    matches = [
                        index
                        for index, option in enumerate(field.options)
                        if selected_key
                        in {
                            self._combobox_option_key(option.label),
                            self._combobox_option_key(option.value),
                        }
                    ]
                    if len(matches) != 1:
                        return FieldWriteResult(
                            accepted=False,
                            validation_message=(
                                "checkbox-group option is not one exact label/value match"
                            ),
                        )
                    checkboxes = await self._choice_group_controls(locator, "checkbox")
                    if len(checkboxes) != len(field.options):
                        return FieldWriteResult(
                            accepted=False,
                            validation_message=(
                                f"checkbox group {field.stable_key!r} changed after mapping: "
                                f"expected {len(field.options)} controls, "
                                f"observed {len(checkboxes)}"
                            ),
                        )
                    await checkboxes[matches[0]].check()
                elif not isinstance(value, bool):
                    return FieldWriteResult(
                        accepted=False, validation_message="checkbox response must be boolean"
                    )
                elif not await locator.is_visible():
                    yes_no_result = await self._write_ashby_yes_no(locator, value)
                    if not yes_no_result.accepted:
                        return yes_no_result
                elif value:
                    await locator.check()
                else:
                    await locator.uncheck()
            else:
                if ashby_field_write:
                    await locator.focus()
                await locator.fill(self._string_value(value))
            if ashby_field_write and field.kind in {
                "text",
                "email",
                "tel",
                "textarea",
                "combobox",
            }:
                await locator.blur()
            if mutation_baseline is not None:
                await self._wait_for_ashby_field_write_settlement(mutation_baseline)
                locator = self._page.locator(field.locator_key).first
                await locator.wait_for(state="attached", timeout=5_000)
            invalid = None if field.kind == "file" else await locator.get_attribute("aria-invalid")
            if invalid == "true":
                return FieldWriteResult(
                    accepted=False,
                    validation_message=(await locator.get_attribute("validationMessage"))
                    or "field reports aria-invalid=true",
                )
        except PlaywrightError as error:
            return FieldWriteResult(accepted=False, validation_message=str(error)[:1000])
        return FieldWriteResult(accepted=True)

    def _is_ashby_page(self) -> bool:
        return (urlsplit(self._page.url).hostname or "").casefold() == "jobs.ashbyhq.com"

    async def _wait_for_ashby_field_write_settlement(
        self,
        baseline: tuple[int, int, int],
        *,
        mutation_start_timeout_ms: int = 5_000,
        quiet_period_ms: int = 250,
    ) -> None:
        """Require one newly tied, successful Ashby field persistence boundary."""

        started_before, succeeded_before, failed_before = baseline
        loop = asyncio.get_running_loop()
        deadline = loop.time() + mutation_start_timeout_ms / 1_000
        while self._ashby_field_mutations_started <= started_before:
            if loop.time() >= deadline:
                raise BrowserSafetyError(
                    "ASHBY_FIELD_UPDATE_TIMEOUT",
                    "Ashby field write produced no tied autosave request",
                )
            await self._page.wait_for_timeout(50)

        remaining_ms = max(1, int((deadline - loop.time()) * 1_000))
        await self._wait_for_ashby_field_mutation_quiescence(
            timeout_ms=remaining_ms,
            quiet_period_ms=quiet_period_ms,
        )
        if self._ashby_field_mutations_failed > failed_before:
            raise BrowserSafetyError(
                "ASHBY_FIELD_UPDATE_REJECTED",
                "Ashby rejected or failed a tied field autosave request",
            )
        if self._ashby_field_mutations_succeeded <= succeeded_before:
            raise BrowserSafetyError(
                "ASHBY_FIELD_UPDATE_TIMEOUT",
                "Ashby field write lacked a successful tied autosave response",
            )

    async def prepare_submission(self) -> None:
        """Settle ATS persistence before the durable submission boundary."""

        await self._wait_for_ashby_field_mutation_quiescence()
        await self._prepare_lever_submission()

    async def click_submit(self) -> SubmissionClickObservation:
        await self._wait_for_ashby_field_mutation_quiescence()
        # Submission controls are dynamic around Greenhouse email
        # verification. Always resolve the current DOM instead of reusing the
        # pre-verification snapshot, whose submit control may be absent or
        # replaced after the code is entered.
        snapshot = await self.snapshot()
        if snapshot.captcha_state is not None and snapshot.captcha_state.blocking:
            raise SubmissionTransportError(
                "CAPTCHA_INTERACTIVE_REQUIRED: interactive CAPTCHA appeared before click",
                click_started=False,
            )
        if snapshot.submit_locator is None:
            raise SubmissionTransportError("submit control is absent", click_started=False)
        verification_before_click = self._email_verification_present(snapshot)
        submit = self._page.locator(snapshot.submit_locator).first
        post_responses: list[Response] = []
        failed_requests: list[dict[str, str | None]] = []
        browser_errors: list[str] = []

        def observe_response(response: Response) -> None:
            if response.request.method == "POST":
                post_responses.append(response)

        def observe_request_failed(request: Request) -> None:
            if len(failed_requests) < 20:
                failed_requests.append({"url": request.url[:2_000], "failure": request.failure})

        def observe_console(message: object) -> None:
            message_type = getattr(message, "type", "")
            if message_type == "error" and len(browser_errors) < 20:
                browser_errors.append(str(getattr(message, "text", message))[:2_000])

        def observe_page_error(error: Exception) -> None:
            if len(browser_errors) < 20:
                browser_errors.append(f"pageerror: {error}"[:2_000])

        self._page.on("response", observe_response)
        self._page.on("requestfailed", observe_request_failed)
        self._page.on("console", observe_console)
        self._page.on("pageerror", observe_page_error)
        try:
            await self._page.evaluate(
                "() => { window.__nopeTrustedSubmitClickObserved = false; }"
            )
            await submit.evaluate(
                """
                element => {
                  const view = element.ownerDocument.defaultView;
                  view.__nopeTrustedSubmitClickObserved = false;
                  element.addEventListener('click', event => {
                    if (event.isTrusted) view.__nopeTrustedSubmitClickObserved = true;
                  }, {capture: true, once: true});
                }
                """
            )
            await submit.click()
            page_text = ""
            # Ashby's legitimate invisible-reCAPTCHA execution window is up to
            # 30 seconds. Keep observing long enough for that client-side flow
            # and the resulting ATS response; this does not interact with or
            # bypass a challenge. Confirmation still fails closed below.
            response_observed_tick: int | None = None
            for tick in range(180):
                await self._page.wait_for_timeout(250)
                page_text = await self._page.locator("body").inner_text()
                if verification_before_click and await self._visible_verification_error_text():
                    break
                if self._terminal_page_state_visible(
                    page_text,
                    allow_verification=not verification_before_click,
                ):
                    break
                if (
                    self._select_submission_response(post_responses) is not None
                    and response_observed_tick is None
                ):
                    response_observed_tick = tick
                if (
                    not verification_before_click
                    and response_observed_tick is not None
                    and tick - response_observed_tick >= 8
                ):
                    break
            refreshed = await self.snapshot()
            response = self._select_submission_response(post_responses)
            body = ""
            if response is not None:
                try:
                    body = await response.text()
                except PlaywrightError:
                    body = ""
            verification_diagnostics = await self._verification_diagnostics(refreshed)
            body = self._redact_verification_secret(body[:20_000], verification_diagnostics.secret)
            error_text = self._redact_verification_secret(
                verification_diagnostics.error_text,
                verification_diagnostics.secret,
            )
            page_text = self._redact_verification_secret(
                page_text,
                verification_diagnostics.secret,
            )
            click_diagnostic = json.dumps(
                {
                    "post_responses": [
                        {"url": item.url[:2_000], "status": item.status}
                        for item in post_responses[-20:]
                    ],
                    "failed_requests": failed_requests,
                    "browser_errors": browser_errors,
                },
                sort_keys=True,
            )[:24_000]
            observation = SubmissionClickObservation(
                click_started=True,
                response_status=response.status if response is not None else None,
                response_url=response.url if response is not None else None,
                confirmation_text=page_text,
                final_url=self._page.url,
                response_body=body,
                email_verification_required=self._email_verification_present(refreshed),
                verification_present_before_click=verification_before_click,
                verification_segment_count=verification_diagnostics.segment_count,
                verification_segments_populated=verification_diagnostics.populated_count,
                verification_submit_enabled=verification_diagnostics.submit_enabled,
                verification_error_text=error_text or None,
                diagnostic=click_diagnostic,
            )
            self._last_submission_observation = observation
            return observation
        except PlaywrightError as error:
            try:
                click_started = bool(
                    await self._page.evaluate(
                        "() => Boolean(window.__nopeTrustedSubmitClickObserved)"
                    )
                )
            except PlaywrightError:
                click_started = False
            if not click_started:
                try:
                    refreshed = await self.snapshot()
                except PlaywrightError:
                    refreshed = None
                if (
                    refreshed is not None
                    and refreshed.captcha_state is not None
                    and refreshed.captcha_state.blocking
                ):
                    raise SubmissionTransportError(
                        "CAPTCHA_INTERACTIVE_REQUIRED: interactive CAPTCHA blocked click dispatch",
                        click_started=False,
                    ) from error
            raise SubmissionTransportError(str(error), click_started=click_started) from error
        finally:
            self._page.remove_listener("response", observe_response)
            self._page.remove_listener("requestfailed", observe_request_failed)
            self._page.remove_listener("console", observe_console)
            self._page.remove_listener("pageerror", observe_page_error)

    async def _wait_for_ashby_field_mutation_quiescence(
        self,
        *,
        timeout_ms: int = 30_000,
        quiet_period_ms: int = 1_500,
    ) -> None:
        if "ashbyhq.com" not in (urlsplit(self._page.url).hostname or "").casefold():
            return
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_ms / 1_000
        quiet_period = quiet_period_ms / 1_000
        while True:
            quiet_for = time.monotonic() - self._last_ashby_field_mutation_activity
            if not self._pending_ashby_field_mutations and quiet_for >= quiet_period:
                return
            if loop.time() >= deadline:
                raise BrowserSafetyError(
                    "ASHBY_FIELD_UPDATE_TIMEOUT",
                    "Ashby form autosaves did not settle before submit",
                )
            await self._page.wait_for_timeout(100)

    async def _prepare_lever_submission(self) -> None:
        """Expose pointer-activated Lever blockers without dispatching a click."""

        hostname = (urlsplit(self._page.url).hostname or "").casefold()
        if hostname != "jobs.lever.co" and not hostname.endswith(".jobs.lever.co"):
            return
        snapshot = await self.snapshot()
        self._raise_for_blocking_captcha(snapshot, stage="before pointer preflight")
        if snapshot.submit_locator is None:
            raise BrowserSafetyError(
                "SUBMIT_CONTROL_ABSENT",
                "Lever submit control is absent before pointer preflight",
            )
        submit = self._page.locator(snapshot.submit_locator).first
        try:
            await submit.hover(timeout=5_000)
            await self._page.wait_for_timeout(250)
            pointed = await self.snapshot()
            self._raise_for_blocking_captcha(pointed, stage="after pointer preflight")
            await submit.click(trial=True, timeout=5_000)
        except BrowserSafetyError:
            raise
        except PlaywrightError as error:
            refreshed = await self.snapshot()
            if refreshed.captcha_state is not None and refreshed.captcha_state.blocking:
                raise BrowserSafetyError(
                    "CAPTCHA_INTERACTIVE_REQUIRED",
                    "interactive CAPTCHA appeared during Lever submit actionability preflight",
                ) from error
            raise BrowserSafetyError(
                "SUBMIT_CONTROL_NOT_ACTIONABLE",
                "Lever submit control failed non-clicking actionability preflight",
            ) from error
        final = await self.snapshot()
        self._raise_for_blocking_captcha(final, stage="after actionability preflight")

    @staticmethod
    def _raise_for_blocking_captcha(snapshot: FormSnapshot, *, stage: str) -> None:
        if snapshot.captcha_state is not None and snapshot.captcha_state.blocking:
            raise BrowserSafetyError(
                "CAPTCHA_INTERACTIVE_REQUIRED",
                f"{snapshot.captcha_provider or 'unknown'} CAPTCHA became interactive {stage}",
            )

    async def email_verification_ready(self) -> bool:
        segmented = self._page.locator('fieldset#email-verification input[id^="security-input-"]')
        segmented_count = await segmented.count()
        if segmented_count > 1:
            values: list[str] = []
            for index in range(segmented_count):
                values.append((await segmented.nth(index).input_value()).strip())
            if not all(len(value) == 1 for value in values):
                return False
            return await self._wait_for_enabled_submit()
        snapshot = await self.snapshot()
        verification_fields = tuple(
            field for field in snapshot.fields if self._email_verification_field(field)
        )
        if len(verification_fields) != 1:
            return False
        locator = self._page.locator(verification_fields[0].locator_key).first
        value = await locator.input_value()
        return bool(value.strip()) and await self._wait_for_enabled_submit()

    async def enter_email_verification_code(self, code: str) -> bool:
        segmented = self._page.locator('fieldset#email-verification input[id^="security-input-"]')
        segmented_count = await segmented.count()
        if segmented_count > 1:
            if len(code) != segmented_count:
                return False
            # Greenhouse's controlled inputs own the auto-advance behavior.
            # Filling each segment directly can race React and clear previously
            # written characters, so type the entire code from the first box.
            await segmented.first.click()
            await segmented.first.press_sequentially(code, delay=50)
            values = [
                (await segmented.nth(index).input_value()).strip()
                for index in range(segmented_count)
            ]
            if values != list(code):
                return False
            return await self.email_verification_ready()
        snapshot = await self.snapshot()
        verification_fields = tuple(
            field for field in snapshot.fields if self._email_verification_field(field)
        )
        if len(verification_fields) != 1:
            return False
        await self._page.locator(verification_fields[0].locator_key).first.fill(code)
        return await self.email_verification_ready()

    async def _wait_for_enabled_submit(self, *, timeout_ms: int = 5_000) -> bool:
        """Require the live visible submit control to become enabled before resuming."""

        deadline = asyncio.get_running_loop().time() + timeout_ms / 1000
        while True:
            if (await self.snapshot()).submit_locator is not None:
                return True
            if asyncio.get_running_loop().time() >= deadline:
                return False
            await self._page.wait_for_timeout(100)

    async def capture_diagnostic(
        self,
        screenshot_path: str,
        dom_path: str,
        metadata_path: str | None = None,
    ) -> None:
        verification_inputs = self._page.locator(
            '#email-verification input, input[autocomplete="one-time-code"], '
            'input[name*="verification" i], input[name*="security" i], '
            "#email-verification-error:visible"
        )
        await self._page.screenshot(
            path=screenshot_path,
            full_page=True,
            mask=[verification_inputs],
        )
        redacted_dom = await self._page.evaluate(
            r"""
            () => {
              const clone = document.documentElement.cloneNode(true);
              clone.querySelectorAll(
                '#email-verification input, input[autocomplete="one-time-code"], ' +
                'input[name*="verification" i], input[name*="security" i], ' +
                'textarea[name="g-recaptcha-response"], ' +
                'textarea[name="h-captcha-response"], ' +
                'input[name="cf-turnstile-response"]'
              ).forEach(element => {
                element.setAttribute('value', '[REDACTED]');
                element.textContent = '';
              });
              return '<!doctype html>\n' + clone.outerHTML;
            }
            """
        )
        current = await self._verification_diagnostics(await self.snapshot())
        redacted_dom = self._redact_verification_secret(redacted_dom, current.secret)
        Path(dom_path).write_text(redacted_dom, encoding="utf-8")
        if metadata_path is not None:
            payload = (
                self._last_submission_observation.model_dump(mode="json")
                if self._last_submission_observation is not None
                else {"diagnostic": "no submission observation captured"}
            )
            Path(metadata_path).write_text(
                json.dumps(payload, indent=2, sort_keys=True),
                encoding="utf-8",
            )

    async def _verification_diagnostics(self, snapshot: FormSnapshot) -> _VerificationDiagnostics:
        segmented = self._page.locator('fieldset#email-verification input[id^="security-input-"]')
        segment_count = await segmented.count()
        values = [
            (await segmented.nth(index).input_value()).strip() for index in range(segment_count)
        ]
        secret = "".join(values) if values and all(values) else ""
        submit_enabled: bool | None = None
        verification_submit = self._page.locator(
            'form button:visible, form input[type="submit"]:visible'
        ).filter(has_text=re.compile(r"submit application", re.IGNORECASE))
        if await verification_submit.count():
            control = verification_submit.first
            submit_enabled = await control.is_enabled() and (
                await control.get_attribute("aria-disabled") != "true"
            )
        elif self._email_verification_present(snapshot):
            submit_enabled = snapshot.submit_locator is not None

        return _VerificationDiagnostics(
            segment_count=segment_count,
            populated_count=sum(bool(value) for value in values),
            submit_enabled=submit_enabled,
            error_text=await self._visible_verification_error_text(),
            secret=secret,
        )

    async def _visible_verification_error_text(self) -> str:
        error_candidates = self._page.locator(
            "#email-verification-error:visible, "
            '.email-verification [role="alert"]:visible, '
            ".email-verification [aria-live]:visible, "
            '.email-verification [class*="error"]:visible'
        )
        errors: list[str] = []
        for index in range(min(await error_candidates.count(), 12)):
            text = " ".join((await error_candidates.nth(index).inner_text()).split())
            if text and text not in errors:
                errors.append(text)
        return " | ".join(errors)[:2_000]

    @staticmethod
    def _redact_verification_secret(value: str, secret: object) -> str:
        redacted = value
        if isinstance(secret, str) and len(secret) >= 4:
            redacted = re.sub(
                re.escape(secret),
                "[REDACTED_VERIFICATION_CODE]",
                redacted,
                flags=re.IGNORECASE,
            )
        return re.sub(
            r"(?i)((?:security|verification|one[- ]time|otp)\s+code"
            r"(?:\s*(?:is|:|=))?\s*)([A-Za-z0-9]{6,12})",
            r"\1[REDACTED_VERIFICATION_CODE]",
            redacted,
        )

    async def close(self) -> None:
        await self._context.close()

    @staticmethod
    def _string_value(value: object) -> str:
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise BrowserSafetyError("FIELD_VALUE_INVALID", "field response must be scalar text")
        return str(value)

    @staticmethod
    def _combobox_option_key(value: str) -> str:
        normalized = " ".join(value.split())
        return re.sub(r"\s+\+\d[\d ()-]*$", "", normalized)

    @classmethod
    def _combobox_match_key(cls, value: str) -> str:
        normalized = cls._combobox_option_key(value)
        # Some school directories append a compact acronym (for example EIT).
        # Do not discard descriptive parentheses such as "please specify".
        normalized = re.sub(r"\s+\([A-Z0-9]{2,10}\)\s*$", "", normalized)
        normalized = normalized.casefold()
        normalized = " ".join(re.sub(r"[^a-z0-9]+", " ", normalized).split())
        if normalized.startswith("iit "):
            normalized = f"indian institute of technology {normalized[4:]}"
        return normalized

    @classmethod
    def _combobox_query_candidates(cls, value: str) -> tuple[str, ...]:
        normalized = " ".join(value.split())
        candidates = [normalized]
        if cls._combobox_match_key(normalized) == "i agree":
            candidates.extend(("Agree", "I acknowledge", "Acknowledge", "Yes"))
        elif cls._combobox_match_key(normalized) == "i disagree":
            candidates.extend(("Disagree", "I do not agree", "No"))
        if normalized.casefold().startswith("iit "):
            candidates.append(f"Indian Institute of Technology {normalized[4:]}")
        return tuple(dict.fromkeys(candidates))

    @classmethod
    def _combobox_accepted_keys(cls, selected: str) -> frozenset[str]:
        selected_key = cls._combobox_match_key(selected)
        if selected_key == "i agree":
            return frozenset(
                cls._combobox_match_key(value)
                for value in ("I Agree", "Agree", "I acknowledge", "Acknowledge", "Yes")
            )
        if selected_key == "i disagree":
            return frozenset(
                cls._combobox_match_key(value)
                for value in ("I Disagree", "Disagree", "I do not agree", "No")
            )
        return frozenset({selected_key})

    async def _write_combobox(self, locator: Locator, selected: str) -> FieldWriteResult:
        accepted_keys = self._combobox_accepted_keys(selected)
        observations: list[str] = []
        for query in self._combobox_query_candidates(selected):
            await locator.click()
            await locator.fill(query)
            visible_options = await self._combobox_options(locator)
            try:
                await visible_options.first.wait_for(state="visible", timeout=5_000)
            except PlaywrightTimeoutError:
                observations.append(f"{query!r}: no visible options")
                continue
            options = await visible_options.all()
            labels = [" ".join((await option.inner_text()).split()) for option in options]
            exact_matches = [
                option
                for option, label in zip(options, labels, strict=True)
                if self._combobox_match_key(label) in accepted_keys
            ]
            matched_labels = [
                " ".join(label.split())
                for label in labels
                if self._combobox_match_key(label) in accepted_keys
            ]
            if len(exact_matches) == 1 or (exact_matches and len(set(matched_labels)) == 1):
                # Some Greenhouse widgets render the same visible option in
                # several overlapping portals. Identical rendered labels are
                # one semantic choice; genuinely different matches remain an
                # ambiguity and fail closed below.
                await exact_matches[0].click()
                return FieldWriteResult(accepted=True)
            observations.append(
                f"{query!r}: "
                + (
                    f"{len(exact_matches)} exact matches among {labels[:8]!r}"
                    if labels
                    else "no visible options"
                )
            )
        return FieldWriteResult(
            accepted=False,
            validation_message=(
                f"combobox has no unique exact match for {selected!r}; " + "; ".join(observations)
            )[:1000],
        )

    async def _combobox_options(self, locator: Locator) -> Locator:
        controlled_id = await locator.get_attribute("aria-controls")
        if controlled_id:
            controlled = self._page.locator(f"[id={json.dumps(controlled_id)}]")
            if await controlled.count():
                return controlled.locator('[role="option"]:visible')
        return self._page.locator('[role="option"]:visible')

    async def _choice_group_controls(
        self,
        locator: Locator,
        input_type: str,
    ) -> list[Locator]:
        container = locator.locator("xpath=ancestor::fieldset[1]")
        if not await container.count():
            container = locator.locator(
                "xpath=ancestor::*["
                "@data-field-path or "
                "contains(concat(' ', normalize-space(@class), ' '), "
                "' application-question ') or "
                "contains(concat(' ', normalize-space(@class), ' '), "
                "' ashby-application-form-field-entry ')][1]"
            )
        if await container.count():
            grouped = container.locator(f'input[type="{input_type}"]')
            if await grouped.count():
                return await grouped.all()
        name = await locator.get_attribute("name")
        if name:
            candidates = await self._page.locator(f'input[type="{input_type}"]').all()
            named = [
                candidate
                for candidate in candidates
                if await candidate.get_attribute("name") == name
            ]
            if named:
                return named
        return [locator]

    async def _write_ashby_yes_no(
        self,
        locator: Locator,
        value: bool,
    ) -> FieldWriteResult:
        """Select Ashby's visible Yes/No buttons backed by one hidden checkbox."""

        container = locator.locator(
            "xpath=ancestor::*["
            "@data-field-path or "
            "contains(concat(' ', normalize-space(@class), ' '), "
            "' ashby-application-form-field-entry ')][1]"
        )
        if await container.count() != 1:
            return FieldWriteResult(
                accepted=False,
                validation_message="hidden checkbox is not one Ashby Yes/No widget",
            )
        buttons = await container.locator("button").all()
        expected = "yes" if value else "no"
        matches = [
            button
            for button in buttons
            if (await button.inner_text()).strip().casefold() == expected
        ]
        if len(matches) != 1:
            return FieldWriteResult(
                accepted=False,
                validation_message="Ashby Yes/No widget lacks one exact visible option",
            )
        await matches[0].click()
        if await locator.is_checked() is not value:
            return FieldWriteResult(
                accepted=False,
                validation_message="Ashby Yes/No backing value did not persist",
            )
        return FieldWriteResult(accepted=True)

    @classmethod
    def _email_verification_present(cls, snapshot: FormSnapshot) -> bool:
        text = snapshot.page_text.casefold()
        return any(cls._email_verification_field(field) for field in snapshot.fields) or any(
            marker in text
            for marker in (
                "security code field",
                "enter the security code",
                "verification code",
                "single-use security code",
            )
        )

    @staticmethod
    def _email_verification_field(field: ObservedField) -> bool:
        text = " ".join((field.stable_key, field.label, field.help_text or "")).casefold()
        return any(
            marker in text
            for marker in (
                "security code",
                "verification code",
                "one-time code",
                "one time code",
                "otp",
            )
        )

    @staticmethod
    def _terminal_page_state_visible(
        page_text: str,
        *,
        allow_verification: bool = True,
    ) -> bool:
        lowered = page_text.casefold()
        confirmation = any(
            marker in lowered
            for marker in (
                "application submitted",
                "application received",
                "thanks for applying",
                "thank you for applying",
            )
        )
        explicit_failure = any(
            marker in lowered
            for marker in (
                "we couldn't submit your application",
                "we could not submit your application",
                "application submission was flagged as possible spam",
            )
        )
        verification = allow_verification and any(
            marker in lowered for marker in ("security code", "verification code")
        )
        return confirmation or explicit_failure or verification

    @staticmethod
    def _select_submission_response(responses: Sequence[object]) -> Response | None:
        typed = tuple(response for response in responses if isinstance(response, Response))
        preferred = tuple(
            response
            for response in typed
            if NativePlaywrightSession._is_submission_response_url(response.url)
        )
        return preferred[-1] if preferred else None

    @staticmethod
    def _is_submission_response_url(url: str) -> bool:
        parsed = urlsplit(url)
        hostname = (parsed.hostname or "").casefold()
        path = parsed.path.rstrip("/").casefold()

        # Ashby sends asynchronous GraphQL mutations for every ordinary field
        # and file write. Those responses can arrive after the submit click but
        # do not mean that an application was created. Admit only its legacy
        # dedicated application endpoint or the exact current final-action
        # mutation observed in a tied live trace.
        if hostname == "jobs.ashbyhq.com":
            if path == "/api/non-user-application-form":
                return True
            operations = {value.casefold() for value in parse_qs(parsed.query).get("op", ())}
            return path == "/api/non-user-graphql" and operations == {
                "apisubmitsingleapplicationformaction"
            }

        if hostname == "jobs.lever.co" or hostname.endswith(".jobs.lever.co"):
            return path.endswith("/apply")

        if hostname == "job-boards.greenhouse.io" or hostname.endswith(".greenhouse.io"):
            return "/jobs/" in path

        return False

    @staticmethod
    def _is_ashby_file_upload_response(response: Response) -> bool:
        return (
            response.request.method == "POST"
            and "ashbyhq.com" in response.url.casefold()
            and "apisetformvaluetofile" in response.url.casefold()
        )

    @staticmethod
    def _is_ashby_field_mutation_request(request: Request) -> bool:
        parsed = urlsplit(request.url)
        return (
            request.method == "POST"
            and (parsed.hostname or "").casefold() == "jobs.ashbyhq.com"
            and parsed.path.rstrip("/").casefold() == "/api/non-user-graphql"
            and "op=apisetformvalue" in parsed.query.casefold()
        )

    async def _file_upload_confirmed(self, locator: Locator, upload_path: str) -> bool:
        expected_name = Path(upload_path).name
        try:
            if await locator.count():
                observed_name = await locator.evaluate(
                    "element => element.files?.[0]?.name || null"
                )
                if observed_name == expected_name:
                    return True
        except PlaywrightError:
            # Some ATS clients replace the input immediately after accepting a
            # file. In that specific case require visible filename evidence.
            pass
        filename = self._page.get_by_text(expected_name, exact=True)
        try:
            await filename.first.wait_for(state="visible", timeout=15_000)
        except PlaywrightTimeoutError:
            return False
        return True


class NativePlaywrightSessionFactory:
    """Lazy native Chromium lifecycle; each browser run receives an isolated context."""

    def __init__(
        self,
        *,
        headless: bool = True,
        persistent_profile_root: Path | None = None,
        reuse_persistent_profile: bool = False,
    ) -> None:
        self._headless = headless
        self._persistent_profile_root = persistent_profile_root
        self._reuse_persistent_profile = reuse_persistent_profile
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._persistent_contexts: list[BrowserContext] = []
        self._start_lock = asyncio.Lock()

    async def create(self, browser_run_id: str) -> BrowserSession:
        async with self._start_lock:
            if self._playwright is None:
                self._playwright = await async_playwright().start()
            if self._persistent_profile_root is not None:
                profile = (
                    self._persistent_profile_root
                    if self._reuse_persistent_profile
                    else self._persistent_profile_root / browser_run_id
                )
                profile.mkdir(parents=True, mode=0o700, exist_ok=True)
                context = await self._playwright.chromium.launch_persistent_context(
                    str(profile),
                    headless=self._headless,
                    accept_downloads=True,
                )
                self._persistent_contexts.append(context)
                page = context.pages[0] if context.pages else await context.new_page()
                return NativePlaywrightSession(context=context, page=page)
            if self._browser is None:
                self._browser = await self._playwright.chromium.launch(headless=self._headless)
        if self._browser is None:
            raise RuntimeError("Playwright browser failed to start")
        context = await self._browser.new_context(accept_downloads=True)
        page = await context.new_page()
        return NativePlaywrightSession(context=context, page=page)

    async def close(self) -> None:
        for context in self._persistent_contexts:
            try:
                await context.close()
            except PlaywrightError:
                pass
        self._persistent_contexts.clear()
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
