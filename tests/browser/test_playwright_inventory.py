from __future__ import annotations

import asyncio
import json

import pytest
from playwright.async_api import async_playwright

from nope.ats.greenhouse import GreenhouseAdapter
from nope.ats.models import FormSnapshot, ObservedField
from nope.browser.errors import BrowserSafetyError, SubmissionTransportError
from nope.browser.playwright import _FORM_SNAPSHOT_SCRIPT, NativePlaywrightSession

pytestmark = pytest.mark.offline


@pytest.mark.asyncio
async def test_inventory_uses_exact_selector_for_id_with_trailing_space() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                '<form><label for="LinkedIn ">LinkedIn</label>'
                '<input id="LinkedIn " required></form>'
            )
            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)
            locator_key = snapshot["fields"][0]["locator_key"]

            assert locator_key == '[id="LinkedIn "]'
            assert await page.locator(locator_key).count() == 1
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_treats_required_url_input_as_fillable_text() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                '<form><label for="linkedin">Linkedin ID</label>'
                '<input id="linkedin" type="url" required></form>'
            )

            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            assert snapshot["fields"][0]["kind"] == "text"
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_never_leaks_adjacent_greenhouse_prompt_into_help_text() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <div class="application--questions">
                    <div class="field-wrapper">
                      <label for="linkedin">Add your LinkedIn Profile url.</label>
                      <textarea id="linkedin" required></textarea>
                    </div>
                    <div class="field-wrapper">
                      <label for="computer">
                        Which computer type do you use; Mac, Linux or PC?
                      </label>
                      <input id="computer" required>
                    </div>
                  </div>
                </form>
                """
            )

            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            linkedin, computer = snapshot["fields"]
            assert "computer type" not in (linkedin["help_text"] or "").casefold()
            assert "linkedin" not in (computer["help_text"] or "").casefold()
            form_map = GreenhouseAdapter().inspect(
                "application-adjacent-help",
                FormSnapshot.model_validate_json(json.dumps(snapshot)),
            )
            assert [mapping.semantic_key for mapping in form_map.mappings] == [
                "linkedin_url",
                "model_required",
            ]
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_understands_ashby_group_requirements_and_autofill() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <div class="ashby-application-form-autofill-pane">
                    <input type="file">
                  </div>
                  <div data-field-path="availability">
                    <fieldset><label class="_required_x ashby-application-form-question-title">
                      Are you available?</label>
                      <input type="radio" name="availability" value="yes" id="yes">
                      <label for="yes">Yes</label>
                      <input type="radio" name="availability" value="no" id="no">
                      <label for="no">No</label>
                    </fieldset>
                  </div>
                  <div data-field-path="interest">
                    <fieldset><label class="_required_x ashby-application-form-question-title">
                      Primary interest</label>
                      <input type="checkbox" name="Backend" id="backend">
                      <label for="backend">Backend</label>
                      <input type="checkbox" name="Frontend" id="frontend">
                      <label for="frontend">Frontend</label>
                    </fieldset>
                  </div>
                  <div data-field-path="source">
                    <fieldset><label class="_required_x ashby-application-form-question-title">
                      How did you hear?</label>
                      <input role="combobox" id="source">
                    </fieldset>
                  </div>
                </form>
                """
            )
            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            assert len(snapshot["fields"]) == 3
            assert [field["kind"] for field in snapshot["fields"]] == [
                "radio",
                "checkbox",
                "combobox",
            ]
            assert all(field["required"] for field in snapshot["fields"])
            assert [option["label"] for option in snapshot["fields"][1]["options"]] == [
                "Backend",
                "Frontend",
            ]
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_and_write_support_ashby_hidden_yes_no_checkbox() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content(
                """
                <style>.ashby-backing-input { display: none; }</style>
                <form>
                  <div class="ashby-application-form-field-entry"
                       data-field-path="sponsorship">
                    <label class="required ashby-application-form-question-title"
                           for="sponsorship">
                      Will you require sponsorship?
                    </label>
                    <div>
                      <button>Yes</button><button>No</button>
                      <input class="ashby-backing-input" type="checkbox" tabindex="-1"
                             name="sponsorship">
                    </div>
                  </div>
                  <button type="submit">Submit Application</button>
                </form>
                <script>
                  const input = document.querySelector('input[name="sponsorship"]');
                  for (const button of document.querySelectorAll(
                    '[data-field-path="sponsorship"] button'
                  )) {
                    button.addEventListener('click', event => {
                      event.preventDefault();
                      input.checked = button.textContent.trim() === 'Yes';
                      input.dataset.selected = button.textContent.trim();
                    });
                  }
                </script>
                """
            )
            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)
            observed = FormSnapshot.model_validate_json(json.dumps(snapshot)).fields[0]
            session = NativePlaywrightSession(context=context, page=page)

            assert observed.stable_key == "sponsorship"
            assert observed.label == "Will you require sponsorship?"
            assert observed.kind == "checkbox"
            assert observed.visible is True
            assert observed.required is True
            assert snapshot["submit_locator"] is not None

            yes_result = await session.write_field(observed, True)
            no_result = await session.write_field(observed, False)

            assert yes_result.accepted is True
            assert no_result.accepted is True
            assert await page.locator('input[name="sponsorship"]').is_checked() is False
            assert (
                await page.locator('input[name="sponsorship"]').get_attribute("data-selected")
                == "No"
            )
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_groups_container_marked_choices_and_supports_number_input() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <li class="application-question">
                    <div class="application-label">
                      Preferred work <span class="required">✱</span>
                    </div>
                    <input type="checkbox" id="backend" name="Backend">
                    <label for="backend">Backend</label>
                    <input type="checkbox" id="frontend" name="Frontend">
                    <label for="frontend">Frontend</label>
                  </li>
                  <li class="application-question">
                    <div class="application-label">
                      Can relocate? <span class="required">✱</span>
                    </div>
                    <input type="radio" id="relocate-yes"><label for="relocate-yes">Yes</label>
                    <input type="radio" id="relocate-no"><label for="relocate-no">No</label>
                  </li>
                  <label for="gpa">GPA</label><input id="gpa" type="number" required>
                </form>
                """
            )

            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            assert len(snapshot["fields"]) == 3
            assert [field["kind"] for field in snapshot["fields"]] == [
                "checkbox",
                "radio",
                "text",
            ]
            assert snapshot["fields"][0]["label"] == "Preferred work ✱"
            assert snapshot["fields"][0]["required"] is True
            assert [option["label"] for option in snapshot["fields"][0]["options"]] == [
                "Backend",
                "Frontend",
            ]
            assert snapshot["fields"][1]["label"] == "Can relocate? ✱"
            assert [option["label"] for option in snapshot["fields"][1]["options"]] == [
                "Yes",
                "No",
            ]
            assert snapshot["fields"][2]["kind"] == "text"

            session = NativePlaywrightSession(context=page.context, page=page)
            checkbox = ObservedField.model_validate_json(json.dumps(snapshot["fields"][0]))
            radio = ObservedField.model_validate_json(json.dumps(snapshot["fields"][1]))
            assert (await session.write_field(checkbox, "Frontend")).accepted is True
            assert (await session.write_field(radio, "No")).accepted is True
            assert await page.locator("#frontend").is_checked() is True
            assert await page.locator("#relocate-no").is_checked() is True
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_reads_lever_sibling_application_labels() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <li class="application-question custom-question">
                    <div>
                      <div class="application-label full-width dropdown">Language 1 ✱</div>
                      <div class="application-field full-width required-field">
                        <select name="cards[languages][field0]" required>
                          <option>Select...</option><option>English</option>
                        </select>
                      </div>
                    </div>
                  </li>
                  <li class="application-question custom-question">
                    <div>
                      <div class="application-label full-width dropdown">Language 2 ✱</div>
                      <div class="application-field full-width required-field">
                        <select name="cards[languages][field1]" required>
                          <option>Select...</option><option>Hindi</option>
                        </select>
                      </div>
                    </div>
                  </li>
                </form>
                """
            )

            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            assert [field["label"] for field in snapshot["fields"]] == [
                "Language 1 ✱",
                "Language 2 ✱",
            ]
            assert all(field["required"] for field in snapshot["fields"])
        finally:
            await browser.close()


@pytest.mark.asyncio
async def test_greenhouse_combobox_matches_iit_to_canonical_school_name() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content(
                """
                <input id="school" role="combobox" aria-controls="school-options">
                <div id="school-options" role="listbox"></div>
                <script>
                  const input = document.querySelector('#school');
                  const listbox = document.querySelector('#school-options');
                  input.addEventListener('input', () => {
                    listbox.innerHTML = '<button role="option">' +
                      'Indian Institute of Technology, Example City</button>';
                    listbox.querySelector('[role="option"]').addEventListener('click', () => {
                      input.dataset.selected = 'canonical-school';
                    });
                  });
                </script>
                """
            )
            session = NativePlaywrightSession(context=context, page=page)
            field = ObservedField(
                stable_key="school--0",
                locator_key="#school",
                label="School*",
                kind="combobox",
                required=True,
            )

            result = await session.write_field(field, "Example Institute of Technology")

            assert result.accepted is True
            assert await page.locator("#school").get_attribute("data-selected") == (
                "canonical-school"
            )
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_combobox_accepts_duplicate_portals_with_identical_exact_labels() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content(
                """
                <input id="city" role="combobox" aria-controls="city-options">
                <div id="city-options" role="listbox"></div>
                <script>
                  const input = document.querySelector('#city');
                  const listbox = document.querySelector('#city-options');
                  input.addEventListener('input', () => {
                    listbox.innerHTML =
                      '<button role="option">Example City, India</button>' +
                      '<button role="option">Example City, India</button>';
                    for (const option of listbox.querySelectorAll('[role="option"]')) {
                      option.addEventListener('click', () => {
                        input.dataset.selected = 'example-city';
                      });
                    }
                  });
                </script>
                """
            )
            session = NativePlaywrightSession(context=context, page=page)
            field = ObservedField(
                stable_key="candidate-location",
                locator_key="#city",
                label="Location (City)",
                kind="combobox",
                required=True,
            )

            result = await session.write_field(field, "Example City, India")

            assert result.accepted is True
            assert await page.locator("#city").get_attribute("data-selected") == "example-city"
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_ashby_file_write_waits_for_tied_persistence_response(tmp_path) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        html = """
            <form>
              <input id="resume" type="file">
              <div id="filename"></div>
            </form>
            <script>
              window.uploadPersisted = false;
              document.querySelector('#resume').addEventListener('change', async event => {
                await fetch(
                  '/api/non-user-graphql?op=ApiSetFormValueToFile',
                  {method: 'POST', body: 'fixture'}
                );
                window.uploadPersisted = true;
                document.querySelector('#filename').textContent = event.target.files[0].name;
              });
            </script>
        """

        async def handle(route) -> None:
            if route.request.method == "POST":
                await asyncio.sleep(0.2)
                await route.fulfill(status=200, body='{"data":{"ok":true}}')
            else:
                await route.fulfill(status=200, content_type="text/html", body=html)

        try:
            await page.route("https://jobs.ashbyhq.com/**", handle)
            await page.goto("https://jobs.ashbyhq.com/acme/application")
            resume = tmp_path / "resume.pdf"
            resume.write_bytes(b"%PDF-1.4\n")
            session = NativePlaywrightSession(context=context, page=page)
            field = ObservedField(
                stable_key="_systemfield_resume",
                locator_key="#resume",
                label="Resume",
                kind="file",
                required=True,
            )

            result = await session.write_field(
                field,
                str(resume),
                upload_path=str(resume),
            )

            assert result.accepted is True
            assert await page.evaluate("window.uploadPersisted") is True
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_submission_preflight_waits_for_delayed_ashby_field_autosave_response() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        html = """
            <form>
              <input id="name">
              <button id="submit" type="button">Submit Application</button>
            </form>
            <script>
              let pending = 0;
              window.blockedByPendingMutation = false;
              window.autosaveFinished = false;
              window.blurCount = 0;
              document.querySelector('#name').addEventListener('blur', () => {
                window.blurCount += 1;
              });
              document.querySelector('#name').addEventListener('input', () => {
                pending += 1;
                fetch('/api/non-user-graphql?op=ApiSetFormValue', {
                  method: 'POST',
                  body: JSON.stringify({value: 'Alex Candidate'})
                }).finally(() => {
                  pending -= 1;
                  window.autosaveFinished = true;
                });
              });
              document.querySelector('#submit').addEventListener('click', () => {
                if (pending !== 0) {
                  window.blockedByPendingMutation = true;
                  return;
                }
                fetch('/api/non-user-application-form', {
                  method: 'POST',
                  body: JSON.stringify({submit: true})
                }).then(() => {
                  document.body.innerHTML = '<p>Thank you for applying</p>';
                });
              });
            </script>
        """

        async def handle(route) -> None:
            if "ApiSetFormValue" in route.request.url:
                await asyncio.sleep(0.5)
                await route.fulfill(status=200, body='{"data":{"setFormValue":{}}}')
            elif route.request.method == "POST":
                await route.fulfill(status=200, body='{"data":{"submitted":true}}')
            else:
                await route.fulfill(status=200, content_type="text/html", body=html)

        try:
            await page.route("https://jobs.ashbyhq.com/**", handle)
            await page.goto("https://jobs.ashbyhq.com/acme/application")
            session = NativePlaywrightSession(context=context, page=page)
            field = ObservedField(
                stable_key="name",
                locator_key="#name",
                label="Name",
                kind="text",
                required=True,
            )

            write_result = await session.write_field(field, "Alex Candidate")

            assert await page.evaluate("window.autosaveFinished") is True
            assert await page.evaluate("window.blurCount") == 1
            await session.prepare_submission()
            observation = await session.click_submit()

            assert write_result.accepted is True
            assert observation.click_started is True
            assert observation.response_status == 200
            assert observation.response_url == (
                "https://jobs.ashbyhq.com/api/non-user-application-form"
            )
            assert "Thank you for applying" in (observation.confirmation_text or "")
            assert await page.evaluate("window.blockedByPendingMutation") is False
            diagnostic = json.loads(observation.diagnostic or "{}")
            assert diagnostic["post_responses"] == [
                {
                    "status": 200,
                    "url": "https://jobs.ashbyhq.com/api/non-user-application-form",
                }
            ]
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_ashby_field_write_rejects_failed_tied_autosave() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        html = """
            <form><label for="name">Name</label><input id="name"></form>
            <script>
              document.querySelector('#name').addEventListener('input', event => {
                fetch('/api/non-user-graphql?op=ApiSetFormValue', {
                  method: 'POST',
                  body: JSON.stringify({value: event.target.value})
                });
              });
            </script>
        """

        async def handle(route) -> None:
            if "ApiSetFormValue" in route.request.url:
                await route.fulfill(status=422, body='{"error":"rejected"}')
            else:
                await route.fulfill(status=200, content_type="text/html", body=html)

        try:
            await page.route("https://jobs.ashbyhq.com/**", handle)
            await page.goto("https://jobs.ashbyhq.com/acme/application")
            session = NativePlaywrightSession(context=context, page=page)
            field = ObservedField(
                stable_key="name",
                locator_key="#name",
                label="Name",
                kind="text",
                required=True,
            )

            with pytest.raises(BrowserSafetyError) as raised:
                await session.write_field(field, "Alex Candidate")

            assert raised.value.code == "ASHBY_FIELD_UPDATE_REJECTED"
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_inventory_excludes_captcha_token_plumbing_but_retains_token_state() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                '<form><textarea name="g-recaptcha-response">ready-token</textarea></form>'
            )

            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            assert snapshot["fields"] == []
            assert snapshot["captcha_state"] == "token_ready"
            assert snapshot["captcha_token_present"] is True
        finally:
            await browser.close()


def test_terminal_page_state_recognizes_supported_confirmation_copy() -> None:
    assert NativePlaywrightSession._terminal_page_state_visible(
        "Thank you for applying to Example Corp"
    )
    assert not NativePlaywrightSession._terminal_page_state_visible("Submit Application")
    assert not NativePlaywrightSession._terminal_page_state_visible(
        "Enter the security code",
        allow_verification=False,
    )


@pytest.mark.asyncio
async def test_inventory_prefers_visible_lever_submit_over_hidden_captcha_submit() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <button id="hcaptchaSubmitBtn" type="submit" class="hidden"
                    style="display:none"></button>
                  <button id="btn-submit" type="button" data-qa="btn-submit">
                    Submit application
                  </button>
                </form>
                """
            )

            snapshot = await page.evaluate(_FORM_SNAPSHOT_SCRIPT)

            assert snapshot["submit_locator"] == "#btn-submit"
        finally:
            await browser.close()


def _lever_pointer_activated_captcha_html() -> str:
    return """
        <form>
          <button id="btn-submit" type="button" data-qa="btn-submit">
            Submit application
          </button>
          <div id="h-captcha" class="h-captcha" data-sitekey="fixture-site-key">
            <iframe id="challenge"
              title="Widget containing checkbox for hCaptcha security challenge"
              srcdoc="<p>fixture challenge</p>"
              style="position:fixed;inset:0;width:100%;height:100%;z-index:2147483647;
                visibility:hidden"></iframe>
          </div>
        </form>
        <script>
          window.submitClickCount = 0;
          const submit = document.querySelector('#btn-submit');
          submit.addEventListener('mouseenter', () => {
            document.querySelector('#challenge').style.visibility = 'visible';
            submit.remove();
          });
          submit.addEventListener('click', () => { window.submitClickCount += 1; });
        </script>
    """


@pytest.mark.asyncio
async def test_lever_preflight_parks_pointer_activated_hcaptcha_without_click() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()

        async def handle(route) -> None:
            await route.fulfill(
                status=200,
                content_type="text/html",
                body=_lever_pointer_activated_captcha_html(),
            )

        try:
            await page.route("https://jobs.lever.co/**", handle)
            await page.goto("https://jobs.lever.co/acme/role/apply")
            session = NativePlaywrightSession(context=context, page=page)
            initial = await session.snapshot()
            assert initial.captcha_state is not None
            assert initial.captcha_state.value == "passive_present"

            with pytest.raises(BrowserSafetyError) as raised:
                await session.prepare_submission()

            assert raised.value.code == "CAPTCHA_INTERACTIVE_REQUIRED"
            assert await page.evaluate("window.submitClickCount") == 0
            blocked = await session.snapshot()
            assert blocked.captcha_state is not None
            assert blocked.captcha_state.value == "interactive_required"
            assert blocked.captcha_provider == "hcaptcha"
            assert blocked.captcha_visible is True
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_submit_refreshes_dynamic_control_after_verification_state_change() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content("<form id='form'></form>")
            session = NativePlaywrightSession(context=context, page=page)
            initial = await session.snapshot()
            assert initial.submit_locator is None
            await page.evaluate(
                """
                () => {
                  const button = document.createElement('button');
                  button.type = 'button';
                  button.id = 'btn-submit';
                  button.textContent = 'Submit application';
                  button.addEventListener('click', () => {
                    document.body.textContent = 'Thank you for applying';
                  });
                  document.querySelector('#form').appendChild(button);
                }
                """
            )

            observation = await session.click_submit()

            assert observation.click_started is True
            assert "Thank you for applying" in (observation.confirmation_text or "")
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_final_verification_submit_waits_for_delayed_confirmation() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <fieldset id="email-verification">
                    <legend>Enter the security code</legend>
                    <input id="security-input-0" value="A">
                    <input id="security-input-1" value="1">
                  </fieldset>
                  <button id="submit" type="button">Submit application</button>
                </form>
                <script>
                  document.querySelector('#submit').addEventListener('click', () => {
                    setTimeout(() => {
                      document.body.textContent = 'Thank you for applying';
                    }, 3000);
                  });
                </script>
                """
            )
            session = NativePlaywrightSession(context=context, page=page)

            observation = await session.click_submit()

            assert observation.click_started is True
            assert "Thank you for applying" in (observation.confirmation_text or "")
            assert observation.email_verification_required is False
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_greenhouse_segmented_code_types_from_first_and_waits_for_enabled_submit() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <fieldset id="email-verification">
                    <legend>Enter the security code</legend>
                    <div id="segments"></div>
                  </fieldset>
                  <button id="submit" type="submit" disabled>Submit application</button>
                </form>
                <script>
                  const wrapper = document.querySelector('#segments');
                  const submit = document.querySelector('#submit');
                  const inputs = Array.from({length: 8}, (_, index) => {
                    const input = document.createElement('input');
                    input.id = `security-input-${index}`;
                    input.maxLength = 1;
                    input.addEventListener('input', () => {
                      if (input.value && inputs[index + 1]) inputs[index + 1].focus();
                      submit.disabled = !inputs.every(item => item.value.length === 1);
                    });
                    wrapper.appendChild(input);
                    return input;
                  });
                </script>
                """
            )
            session = NativePlaywrightSession(context=context, page=page)

            assert await session.enter_email_verification_code("A1B2C3D4") is True
            segments = page.locator('input[id^="security-input-"]')
            assert [await segments.nth(index).input_value() for index in range(8)] == [
                "A",
                "1",
                "B",
                "2",
                "C",
                "3",
                "D",
                "4",
            ]
            assert await page.locator("#submit").is_enabled()
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_final_verification_diagnostics_are_complete_and_redact_code(tmp_path) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.route(
                "https://job-boards.greenhouse.io/acme/jobs/1",
                lambda route: route.fulfill(
                    status=422,
                    headers={
                        "access-control-allow-origin": "*",
                        "content-type": "application/json",
                    },
                    body='{"error":"verification code A1B2C3D4 is invalid"}',
                ),
            )
            await page.set_content(
                """
                <form>
                  <div class="email-verification">
                    <fieldset id="email-verification">
                      <legend>Enter the security code</legend>
                      <div id="segments"></div>
                      <p id="email-verification-error" role="alert" hidden></p>
                    </fieldset>
                  </div>
                  <button id="submit" type="button">Submit application</button>
                </form>
                <script>
                  const code = 'A1B2C3D4';
                  const wrapper = document.querySelector('#segments');
                  Array.from(code).forEach((value, index) => {
                    const input = document.createElement('input');
                    input.id = `security-input-${index}`;
                    input.value = value;
                    wrapper.appendChild(input);
                  });
                  document.querySelector('#submit').addEventListener('click', async () => {
                    const response = await fetch(
                      'https://job-boards.greenhouse.io/acme/jobs/1',
                      {method: 'POST'}
                    );
                    const payload = await response.json();
                    const error = document.querySelector('#email-verification-error');
                    error.textContent = payload.error;
                    error.hidden = false;
                  });
                </script>
                """
            )
            session = NativePlaywrightSession(context=context, page=page)

            observation = await session.click_submit()

            assert observation.response_status == 422
            assert observation.response_url == ("https://job-boards.greenhouse.io/acme/jobs/1")
            assert observation.verification_present_before_click is True
            assert observation.email_verification_required is True
            assert observation.verification_segment_count == 8
            assert observation.verification_segments_populated == 8
            assert observation.verification_submit_enabled is True
            assert "A1B2C3D4" not in (observation.response_body or "")
            assert "A1B2C3D4" not in (observation.verification_error_text or "")
            assert "[REDACTED_VERIFICATION_CODE]" in (observation.verification_error_text or "")

            screenshot_path = tmp_path / "verification.png"
            dom_path = tmp_path / "verification.html"
            metadata_path = tmp_path / "verification.json"
            await session.capture_diagnostic(
                str(screenshot_path), str(dom_path), str(metadata_path)
            )

            assert screenshot_path.is_file()
            assert "A1B2C3D4" not in dom_path.read_text(encoding="utf-8")
            assert "A1B2C3D4" not in metadata_path.read_text(encoding="utf-8")
            assert "[REDACTED]" in dom_path.read_text(encoding="utf-8")
        finally:
            await context.close()
            await browser.close()


@pytest.mark.asyncio
async def test_disabled_greenhouse_verification_submit_is_never_clicked() -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await browser.new_context()
        page = await context.new_page()
        try:
            await page.set_content(
                """
                <form>
                  <fieldset id="email-verification">
                    <legend>Enter the security code</legend>
                    <input id="security-input-0" value="A">
                    <input id="security-input-1" value="1">
                  </fieldset>
                  <button id="submit" type="submit" disabled>Submit application</button>
                </form>
                """
            )
            session = NativePlaywrightSession(context=context, page=page)

            with pytest.raises(
                SubmissionTransportError, match="submit control is absent"
            ) as caught:
                await session.click_submit()

            assert caught.value.click_started is False
        finally:
            await context.close()
            await browser.close()
