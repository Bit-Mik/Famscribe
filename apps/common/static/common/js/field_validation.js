(() => {
    const template = document.getElementById('field-warning-template');
    if (!template) return;
    const states = new WeakMap();
    const messages = new WeakSet();
    let nextId = 0;
    const controls = (form) =>
        [...form.elements].filter((field) => field.matches('input, select, textarea'));
    const isChoice = (field) => ['checkbox', 'radio'].includes(field.type);

    const error = (field) => {
        if (!field.willValidate) return '';
        const empty =
            field.type === 'file'
                ? !field.files.length
                : isChoice(field)
                  ? field.validity.valueMissing
                  : !field.value.trim();
        if (field.required && empty)
            return (
                field.dataset.requiredMessage ||
                (field.type === 'file'
                    ? 'Choose a file.'
                    : field.tagName === 'SELECT'
                      ? 'Choose an option.'
                      : isChoice(field)
                        ? 'Select this option to continue.'
                        : 'Fill in this field.')
            );
        if (field.validity.customError) return field.validationMessage;
        if (field.type === 'file' && field.files.length && field.dataset.uploadMaxBytes) {
            const file = field.files[0];
            const extension = '.' + file.name.split('.').at(-1).toLowerCase();
            if (!field.accept.split(',').includes(extension))
                return 'Choose a supported file format.';
            if (!file.size) return 'Choose a file that is not empty.';
            if (file.size > Number(field.dataset.uploadMaxBytes))
                return `Choose a file no larger than ${Number(field.dataset.uploadMaxBytes) / 1048576} MB.`;
        }
        if (
            field.dataset.minPaidPrice &&
            field.value &&
            Number(field.value) !== 0 &&
            Number(field.value) < Number(field.dataset.minPaidPrice)
        )
            return `Paid items must cost at least ₹${field.dataset.minPaidPrice}. Use 0 for free.`;
        if (field.validity.valid) return '';
        if (field.dataset.invalidMessage) return field.dataset.invalidMessage;
        if (field.validity.typeMismatch)
            return field.type === 'email' ? 'Enter a valid email address.' : 'Enter a valid link.';
        if (field.validity.rangeUnderflow) return `Enter ${field.min} or more.`;
        if (field.validity.rangeOverflow) return `Enter ${field.max} or less.`;
        if (field.validity.tooShort) return `Use at least ${field.minLength} characters.`;
        if (field.validity.tooLong) return `Use no more than ${field.maxLength} characters.`;
        return 'Check this field.';
    };

    const prepare = (field) => {
        if (states.has(field)) return states.get(field);
        field.dataset.validationControl = '';
        const originalParent = field.parentElement;
        let wrapper = originalParent.classList.contains('field-control') ? originalParent : null;
        if (!wrapper) {
            if (isChoice(field)) {
                wrapper = field.closest('label') || originalParent;
                wrapper.classList.add('field-control', 'field-control-choice');
            } else if (field.type === 'file' && getComputedStyle(field).display === 'none') {
                // Custom upload areas keep their existing picker and preview behavior.
                wrapper = field.closest('[data-upload-control], label') || originalParent;
                wrapper.classList.add('field-control', 'field-control-upload');
                if (!wrapper.querySelector('[data-upload-picker]')) wrapper.tabIndex = 0;
            } else {
                const group = document.createElement('span');
                group.className = 'field-state-auto';
                group.dataset.fieldState = '';
                for (const name of ['flex-1', 'min-w-0', 'max-w-xs', 'max-w-sm'])
                    if (field.classList.contains(name)) group.classList.add(name);
                wrapper = document.createElement('span');
                wrapper.className = 'field-control field-control-auto';
                field.before(group);
                group.append(wrapper);
                wrapper.append(field);
            }
        }
        if (field.tagName === 'SELECT') wrapper.classList.add('field-control-select');
        const container = originalParent.closest('[data-field-state]') || originalParent;
        let warning = wrapper.querySelector('[data-field-warning]');
        if (!warning) {
            warning = template.content.firstElementChild.cloneNode(true);
            wrapper.append(warning);
        }
        let message =
            container.querySelector('[data-field-error]') ||
            (field.id && document.getElementById(`${field.id}_error`)) ||
            originalParent.querySelector('.errorlist:not(.nonfield)');
        if (!message || messages.has(message)) {
            message = document.createElement('span');
            message.dataset.fieldError = '';
            message.className = 'field-error';
            wrapper.after(message);
        }
        message.classList.add('field-error');
        messages.add(message);
        if (!message.id) message.id = `field-error-${++nextId}`;
        message.setAttribute('aria-live', 'polite');
        const describedBy = new Set((field.getAttribute('aria-describedby') || '').split(/\s+/));
        describedBy.delete('');
        describedBy.add(message.id);
        field.setAttribute('aria-describedby', [...describedBy].join(' '));
        wrapper
            .querySelector('[data-upload-picker]')
            ?.setAttribute('aria-describedby', [...describedBy].join(' '));
        const state = { wrapper, warning, message };
        states.set(field, state);
        return state;
    };

    const mark = (field, message) => {
        if (!message && !states.has(field)) return;
        const state = prepare(field);
        field.setAttribute('aria-invalid', message ? 'true' : 'false');
        state.warning.hidden = !message;
        state.wrapper.classList.toggle('field-has-error', !!message);
        state.message.textContent = message;
    };

    window.FamscribeValidation = {
        setError: mark,
        validateField(field) {
            const message = error(field);
            mark(field, message);
            return !message;
        },
    };

    const initialize = (form) => {
        const fields = controls(form);
        if (!fields.length) return;
        form.dataset.validationForm = '';
        form.noValidate = true;
        form.querySelectorAll('[data-validation-field]').forEach((metadata) => {
            fields
                .filter((field) => field.name === metadata.dataset.validationField)
                .forEach((field) => {
                    if (
                        metadata.hasAttribute('data-required') &&
                        !metadata.hasAttribute('data-existing-file')
                    )
                        field.required = true;
                    if (metadata.dataset.error.trim() && !states.has(field))
                        mark(field, metadata.dataset.error.trim());
                });
        });
        fields.forEach((field) => {
            if (states.has(field) || field.type === 'hidden') return;
            const invalid = field.getAttribute('aria-invalid') === 'true';
            const serverErrors = field.id ? document.getElementById(`${field.id}_error`) : null;
            if (invalid || serverErrors?.textContent.trim()) {
                const existing = field
                    .closest('[data-field-state]')
                    ?.querySelector('[data-field-error]');
                mark(
                    field,
                    existing?.textContent.trim() ||
                        serverErrors?.textContent.trim() ||
                        'Check this field.',
                );
            } else if (field.required || field.hasAttribute('data-validation-control')) {
                prepare(field);
            }
        });
    };

    // Capture runs before inline, AJAX and HTMX handlers. Valid submissions keep
    // their existing handlers; incomplete forms cannot start payments or requests.
    document.addEventListener(
        'submit',
        (event) => {
            const form = event.target;
            if (!(form instanceof HTMLFormElement) || event.submitter?.formNoValidate) return;
            initialize(form);
            let firstInvalid;
            controls(form).forEach((field) => {
                const message = error(field);
                mark(field, message);
                if (message && !firstInvalid) firstInvalid = field;
            });
            if (firstInvalid) {
                event.preventDefault();
                event.stopImmediatePropagation();
                const state = prepare(firstInvalid);
                (firstInvalid.getClientRects().length
                    ? firstInvalid
                    : state.wrapper.querySelector('[data-upload-picker]') || state.wrapper
                ).focus();
            }
        },
        true,
    );

    for (const name of ['input', 'change'])
        document.addEventListener(name, (event) => {
            const field = event.target;
            if (
                !(field instanceof Element) ||
                !field.matches('input, select, textarea') ||
                !field.form
            )
                return;
            if (field.type === 'radio')
                controls(field.form)
                    .filter((other) => other.name === field.name)
                    .forEach((other) => {
                        if (other.getAttribute('aria-invalid') === 'true')
                            mark(other, error(other));
                    });
            else if (
                field.getAttribute('aria-invalid') === 'true' ||
                field.form.hasAttribute('data-live-validation') ||
                field.hasAttribute('data-upload-max-bytes') ||
                field.hasAttribute('data-min-paid-price')
            )
                mark(field, error(field));
        });
    document.addEventListener('reset', (event) => {
        if (event.target instanceof HTMLFormElement)
            controls(event.target).forEach((field) => mark(field, ''));
    });

    document.querySelectorAll('form').forEach(initialize);
    [...document.querySelectorAll('[aria-invalid="true"]')]
        .find((field) => field.getClientRects().length)
        ?.focus();
    new MutationObserver((mutations) => {
        const forms = new Set();
        for (const mutation of mutations)
            for (const node of mutation.addedNodes) {
                if (!(node instanceof Element)) continue;
                if (node.matches('form')) forms.add(node);
                node.querySelectorAll('form').forEach((form) => forms.add(form));
                if (node.matches('input, select, textarea') && node.form) forms.add(node.form);
            }
        forms.forEach(initialize);
    }).observe(document.body, { childList: true, subtree: true });
})();
