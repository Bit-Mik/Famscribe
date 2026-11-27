(() => {
    const form = document.querySelector('[data-product-form]');
    const policyNode = document.getElementById('product-upload-policy');
    const validation = window.FamscribeValidation;
    if (!form || !policyNode || !validation) return;
    const policy = JSON.parse(policyNode.textContent);
    const submit = form.querySelector('[data-product-submit]');
    const formError = form.querySelector('[data-product-form-error]');
    const pending = new Set();
    const revisions = new WeakMap();
    let sending = false;
    let previousFocus;
    const fields = () => [...form.elements].filter((field) => field.matches('input, textarea'));
    const syncSubmit = () => {
        submit.disabled =
            sending ||
            pending.size > 0 ||
            fields().some(
                (field) =>
                    field.getAttribute('aria-invalid') === 'true' ||
                    (field.willValidate && !field.validity.valid),
            );
    };
    new MutationObserver(syncSubmit).observe(form, {
        attributes: true,
        subtree: true,
        attributeFilter: ['aria-invalid'],
    });

    window.openProductModal = () => {
        const backdrop = document.getElementById('product-modal-backdrop');
        const modal = document.getElementById('product-modal');
        if (!backdrop || !modal) return;
        previousFocus = document.activeElement;
        backdrop.classList.remove('hidden');
        void backdrop.offsetWidth;
        backdrop.classList.remove('opacity-0');
        modal.classList.remove('scale-95', 'opacity-0');
        document.body.style.overflow = 'hidden';
        form.elements.title.focus();
    };
    window.closeProductModal = () => {
        const backdrop = document.getElementById('product-modal-backdrop');
        if (!backdrop || sending) return;
        backdrop.classList.add('hidden', 'opacity-0');
        document.getElementById('product-modal').classList.add('scale-95', 'opacity-0');
        document.body.style.overflow = '';
        previousFocus?.focus();
    };
    const backdrop = document.getElementById('product-modal-backdrop');
    backdrop?.addEventListener('click', (event) => {
        if (event.target === backdrop) window.closeProductModal();
    });
    backdrop?.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') window.closeProductModal();
        if (event.key !== 'Tab') return;
        const focusable = [
            ...backdrop.querySelectorAll('button, input, textarea, [tabindex="0"]'),
        ].filter((element) => !element.disabled && element.getClientRects().length);
        const first = focusable[0];
        const last = focusable.at(-1);
        if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
        }
    });

    const updatePrice = (field) => {
        field.setCustomValidity('');
        const value = field.value.trim();
        if (value && !/^\d+(?:\.\d{1,2})?$/.test(value))
            field.setCustomValidity('Enter a price with up to two decimal places.');
        else if (Number(value) > 999999.99)
            field.setCustomValidity('The price cannot exceed ₹999,999.99.');
        else if (value && Number(value) !== 0 && Number(value) * 100 < policy.min_paid_price_paise)
            field.setCustomValidity(
                `Paid products must cost at least ₹${policy.min_paid_price_paise / 100}. Use 0 for free.`,
            );
        validation.validateField(field);
        syncSubmit();
    };
    for (const field of fields().filter(
        (field) => field.type !== 'file' && field.type !== 'hidden',
    )) {
        const update = () => {
            if (field.hasAttribute('data-product-price')) updatePrice(field);
            else {
                field.setCustomValidity('');
                validation.validateField(field);
                syncSubmit();
            }
        };
        field.addEventListener('input', update);
        field.addEventListener('blur', update);
    }

    const signatureMatches = (bytes, rule) =>
        rule.headers.some((hex) => {
            const signature = hex.match(/../g).map((value) => parseInt(value, 16));
            return signature.every((byte, index) => bytes[rule.offset + index] === byte);
        });
    const validateFile = async (file, kind) => {
        const extension = '.' + file.name.split('.').at(-1).toLowerCase();
        const extensions = kind === 'image' ? policy.image_extensions : policy.extensions;
        const maximum = kind === 'image' ? policy.image_max_bytes : policy.max_bytes;
        if (!extensions.includes(extension))
            return kind === 'image'
                ? 'Choose a JPG, PNG, WebP or GIF image.'
                : 'This format is not supported. Choose an image, document, archive, video or audio file.';
        if (!file.size) return 'Choose a file that is not empty.';
        if (file.size > maximum) return `Choose a file smaller than ${maximum / 1048576} MB.`;
        const bytes = new Uint8Array(await file.slice(0, 16).arrayBuffer());
        const validSignature = (policy.signatures[extension] || []).every((rule) =>
            signatureMatches(bytes, rule),
        );
        if (!validSignature) return `Choose a valid ${extension.slice(1).toUpperCase()} file.`;
        if (
            extension === '.mp3' &&
            !(bytes[0] === 73 && bytes[1] === 68 && bytes[2] === 51) &&
            !(bytes[0] === 255 && (bytes[1] & 224) === 224)
        )
            return 'Choose a valid MP3 audio file.';
        if (extension === '.aac' && !(bytes[0] === 255 && (bytes[1] & 246) === 240))
            return 'Choose a valid AAC audio file.';
        if (extension === '.svg') {
            const text = await file.text();
            if (/<!DOCTYPE|<!ENTITY/i.test(text))
                return 'SVG images must not contain document types or entity declarations.';
            const xml = new DOMParser().parseFromString(text, 'image/svg+xml');
            if (xml.querySelector('parsererror') || xml.documentElement.localName !== 'svg')
                return 'Choose a valid SVG image.';
        }
        if (
            policy.product_image_extensions.includes(extension) &&
            !['.tif', '.tiff'].includes(extension)
        ) {
            let image;
            try {
                image = await createImageBitmap(file);
                if (image.width * image.height > policy.image_max_pixels)
                    return 'Images must contain at most 20 million pixels.';
            } catch {
                return 'Choose a valid image.';
            } finally {
                image?.close();
            }
        }
        return '';
    };

    const checkUpload = async (field, zone) => {
        const revision = (revisions.get(field) || 0) + 1;
        revisions.set(field, revision);
        field.setCustomValidity('');
        const selection = zone.querySelector('[data-upload-selection]');
        const file = field.files[0];
        if (!file) {
            pending.delete(field);
            selection.hidden = true;
            validation.validateField(field);
            syncSubmit();
            return;
        }
        pending.add(field);
        validation.setError(field, '');
        selection.hidden = false;
        selection.textContent = `${file.name} · ${(file.size / 1048576).toFixed(2)} MB · Checking file…`;
        syncSubmit();
        let message;
        try {
            message = await validateFile(file, zone.dataset.uploadKind);
        } catch {
            message = 'This file could not be read. Choose it again.';
        }
        if (revisions.get(field) !== revision) return;
        pending.delete(field);
        field.setCustomValidity(message);
        validation.validateField(field);
        selection.textContent = `${file.name} · ${(file.size / 1048576).toFixed(2)} MB`;
        syncSubmit();
    };

    const receiveFiles = (field, files) => {
        if (files.length !== 1) {
            revisions.set(field, (revisions.get(field) || 0) + 1);
            pending.delete(field);
            field.setCustomValidity('Choose one file for this field.');
            validation.validateField(field);
            syncSubmit();
            return;
        }
        const transfer = new DataTransfer();
        transfer.items.add(files[0]);
        field.files = transfer.files;
        field.dispatchEvent(new Event('change', { bubbles: true }));
    };
    const attachDrop = (zone, receive) => {
        zone.addEventListener('dragover', (event) => {
            if (!event.dataTransfer.types.includes('Files')) return;
            event.preventDefault();
            event.dataTransfer.dropEffect = 'copy';
            zone.classList.add('is-dragging');
        });
        zone.addEventListener('dragleave', (event) => {
            if (!zone.contains(event.relatedTarget)) zone.classList.remove('is-dragging');
        });
        zone.addEventListener('drop', (event) => {
            event.preventDefault();
            zone.classList.remove('is-dragging');
            receive(event.dataTransfer.files);
        });
    };
    for (const zone of form.querySelectorAll('[data-upload-control]')) {
        const field = zone.querySelector('input[type=file]');
        field.accept = (
            zone.dataset.uploadKind === 'image' ? policy.image_extensions : policy.extensions
        ).join(',');
        field.addEventListener('change', () => checkUpload(field, zone));
        zone.addEventListener('click', (event) => {
            if (!event.target.closest('input, label')) field.click();
        });
        zone.addEventListener('keydown', (event) => {
            if (event.target === zone && ['Enter', ' '].includes(event.key)) {
                event.preventDefault();
                field.click();
            }
        });
        attachDrop(zone, (files) => receiveFiles(field, files));
    }
    const launch = document.querySelector('[data-upload-launch]');
    if (launch) {
        const pick = () => {
            window.openProductModal();
            form.elements.digital_file.click();
        };
        launch.addEventListener('click', pick);
        launch.addEventListener('keydown', (event) => {
            if (['Enter', ' '].includes(event.key)) {
                event.preventDefault();
                pick();
            }
        });
        attachDrop(launch, (files) => {
            window.openProductModal();
            receiveFiles(form.elements.digital_file, files);
        });
    }
    document.addEventListener('dragover', (event) => {
        if (event.dataTransfer.types.includes('Files')) event.preventDefault();
    });
    document.addEventListener('drop', (event) => {
        if (event.dataTransfer.types.includes('Files')) event.preventDefault();
    });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (sending || pending.size) return;
        updatePrice(form.elements.price_in_inr);
        if (!form.checkValidity()) return;
        sending = true;
        syncSubmit();
        formError.textContent = '';
        try {
            const response = await fetch(form.action || location.href, {
                method: 'POST',
                body: new FormData(form),
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
            });
            const data = await response.json();
            if (response.ok && data.success) {
                location.assign(data.redirect_url || '/dashboard/products/');
                return;
            }
            let first;
            for (const [name, errors] of Object.entries(data.errors || {})) {
                const field = form.elements.namedItem(name);
                const message = errors.join(' ');
                if (field?.setCustomValidity) {
                    field.setCustomValidity(message);
                    validation.setError(field, message);
                    first ||= field;
                } else window.FamscribeNotifications.show(message);
            }
            first?.focus();
            if (!Object.keys(data.errors || {}).length)
                window.FamscribeNotifications.show(
                    'Your product could not be saved. Please try again.',
                );
        } catch {
            window.FamscribeNotifications.show(
                'Your product could not be saved. Check your connection and try again.',
            );
        } finally {
            sending = false;
            syncSubmit();
        }
    });
    if (backdrop && !backdrop.classList.contains('hidden')) {
        window.openProductModal();
        form.querySelector('[aria-invalid="true"]')?.focus();
    }
    syncSubmit();
})();
