from __future__ import annotations

import json

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Request,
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

_FORM_SNAPSHOT_SCRIPT = r"""
() => {
  const form = document.querySelector('form');
  const root = form || document.body;
  const controls = Array.from(root.querySelectorAll('input, textarea, select'));
  const seenRadio = new Set();
  const fields = [];

  function esc(value) { return CSS.escape(String(value)); }
  function locator(element) {
    if (element.id) return '#' + esc(element.id);
    if (element.name) return element.tagName.toLowerCase() + '[name="' + esc(element.name) + '"]';
    return element.tagName.toLowerCase() + ':nth-of-type(' +
      (Array.from(element.parentElement?.children || []).filter(x => x.tagName === element.tagName)
        .indexOf(element) + 1) + ')';
  }
  function label(element) {
    if (element.id) {
      const explicit = document.querySelector('label[for="' + esc(element.id) + '"]');
      if (explicit?.textContent) return explicit.textContent.trim();
    }
    const wrapping = element.closest('label');
    if (wrapping?.textContent) return wrapping.textContent.trim();
    const fieldset = element.closest('fieldset');
    const legend = fieldset?.querySelector('legend');
    if (legend?.textContent) return legend.textContent.trim();
    return element.getAttribute('aria-label') || element.getAttribute('placeholder') ||
      element.name || element.id || 'unlabeled field';
  }
  function help(element) {
    const describedBy = element.getAttribute('aria-describedby');
    if (!describedBy) return null;
    return describedBy.split(/\s+/).map(id => document.getElementById(id)?.textContent?.trim())
      .filter(Boolean).join(' ') || null;
  }
  function visible(element) {
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden' &&
      element.getClientRects().length > 0;
  }

  for (const element of controls) {
    const tag = element.tagName.toLowerCase();
    const inputType = tag === 'input' ? (element.type || 'text').toLowerCase() : tag;
    if (inputType === 'submit' || inputType === 'button' || inputType === 'reset' ||
        inputType === 'image') continue;
    if (inputType === 'radio') {
      const key = element.name || element.id;
      if (seenRadio.has(key)) continue;
      seenRadio.add(key);
      const radios = controls.filter(candidate => candidate.type === 'radio' &&
        (candidate.name || candidate.id) === key);
      fields.push({
        stable_key: key || label(element), locator_key: locator(element), label: label(element),
        help_text: help(element), kind: 'radio', required: radios.some(x => x.required),
        visible: radios.some(visible), disabled: radios.every(x => x.disabled),
        options: radios.map(x => ({value: x.value, label: label(x)})),
      });
      continue;
    }
    let kind = inputType;
    if (!['text','email','tel','textarea','select','checkbox','file','hidden'].includes(kind)) {
      kind = 'unsupported';
    }
    fields.push({
      stable_key: element.name || element.id || label(element), locator_key: locator(element),
      label: label(element), help_text: help(element), kind,
      required: Boolean(element.required || element.getAttribute('aria-required') === 'true'),
      visible: visible(element), disabled: Boolean(element.disabled),
      options: tag === 'select' ? Array.from(element.options).map(option => ({
        value: option.value, label: option.textContent?.trim() || option.value,
      })) : [],
    });
  }
  const iframeUrls = Array.from(document.querySelectorAll('iframe'))
    .map(frame => frame.src).filter(Boolean);
  const submit = root.querySelector(
    'button[type="submit"], input[type="submit"], button:not([type])'
  );
  return {
    final_url: window.location.href,
    form_locator: form?.id ? '#' + esc(form.id) : (form ? 'form' : 'body'),
    fields,
    page_text: document.body?.innerText || '',
    iframe_urls: iframeUrls,
    submit_locator: submit ? locator(submit) : null,
    role_active: !/(position|role|job) (is |has been )?(closed|filled|no longer available)/i
      .test(document.body?.innerText || ''),
  };
}
"""


class NativePlaywrightSession(BrowserSession):
    def __init__(self, *, context: BrowserContext, page: Page) -> None:
        self._context = context
        self._page = page
        self._last_snapshot: FormSnapshot | None = None
        self._navigation_error: BrowserSafetyError | None = None

    async def navigate(
        self,
        url: str,
        *,
        navigation_guard: NavigationGuard,
    ) -> str:
        async def guard_navigation(route: Route, request: Request) -> None:
            top_level = (
                request.is_navigation_request() and request.frame == self._page.main_frame
            )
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
        try:
            if field.kind == "file":
                if upload_path is None:
                    return FieldWriteResult(
                        accepted=False, validation_message="upload path missing"
                    )
                await locator.set_input_files(upload_path)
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
            elif field.kind == "radio":
                selected = self._string_value(value)
                group_name = await locator.get_attribute("name")
                if group_name is None:
                    return FieldWriteResult(
                        accepted=False, validation_message="radio group has no stable name"
                    )
                group = self._page.locator(f'input[type="radio"][name="{group_name}"]')
                options = await group.all()
                matched = False
                for index, observed_option in enumerate(field.options):
                    if selected in {observed_option.value, observed_option.label}:
                        await options[index].check()
                        matched = True
                        break
                if not matched:
                    return FieldWriteResult(
                        accepted=False, validation_message="radio option is not an exact match"
                    )
            elif field.kind == "checkbox":
                if not isinstance(value, bool):
                    return FieldWriteResult(
                        accepted=False, validation_message="checkbox response must be boolean"
                    )
                if value:
                    await locator.check()
                else:
                    await locator.uncheck()
            else:
                await locator.fill(self._string_value(value))
            invalid = await locator.get_attribute("aria-invalid")
            if invalid == "true":
                return FieldWriteResult(
                    accepted=False,
                    validation_message=(await locator.get_attribute("validationMessage"))
                    or "field reports aria-invalid=true",
                )
        except PlaywrightError as error:
            return FieldWriteResult(accepted=False, validation_message=str(error)[:1000])
        return FieldWriteResult(accepted=True)

    async def click_submit(self) -> SubmissionClickObservation:
        snapshot = self._last_snapshot or await self.snapshot()
        if snapshot.submit_locator is None:
            raise SubmissionTransportError("submit control is absent", click_started=False)
        submit = self._page.locator(snapshot.submit_locator).first
        try:
            async with self._page.expect_response(
                lambda response: response.request.method == "POST", timeout=15_000
            ) as response_info:
                await submit.click()
            response = await response_info.value
            body = await response.text()
            page_text = await self._page.locator("body").inner_text()
            return SubmissionClickObservation(
                click_started=True,
                response_status=response.status,
                confirmation_text=page_text,
                final_url=self._page.url,
                response_body=body[:20_000],
            )
        except PlaywrightTimeoutError as error:
            raise SubmissionTransportError(str(error), click_started=True) from error
        except PlaywrightError as error:
            raise SubmissionTransportError(str(error), click_started=True) from error

    async def close(self) -> None:
        await self._context.close()

    @staticmethod
    def _string_value(value: object) -> str:
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise BrowserSafetyError("FIELD_VALUE_INVALID", "field response must be scalar text")
        return str(value)


class NativePlaywrightSessionFactory:
    """Lazy native Chromium lifecycle; each browser run receives an isolated context."""

    def __init__(self, *, headless: bool = True) -> None:
        self._headless = headless
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None

    async def create(self, browser_run_id: str) -> BrowserSession:
        del browser_run_id
        if self._playwright is None:
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(headless=self._headless)
        if self._browser is None:
            raise RuntimeError("Playwright browser failed to start")
        context = await self._browser.new_context(accept_downloads=True)
        page = await context.new_page()
        return NativePlaywrightSession(context=context, page=page)

    async def close(self) -> None:
        if self._browser is not None:
            await self._browser.close()
            self._browser = None
        if self._playwright is not None:
            await self._playwright.stop()
            self._playwright = None
