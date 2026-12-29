(() => {
    const links = [...document.querySelectorAll(".workflow-nav a")];
    const steps = links
        .map((link) => ({ link, target: document.querySelector(link.getAttribute("href")) }))
        .filter((step) => step.target);

    if (!steps.length) return;

    const markCurrent = (currentTarget) => {
        for (const { link, target } of steps) {
            if (target === currentTarget) {
                link.setAttribute("aria-current", "step");
            } else {
                link.removeAttribute("aria-current");
            }
        }
    };

    markCurrent(steps[0].target);

    if ("IntersectionObserver" in window) {
        const observer = new IntersectionObserver((entries) => {
            const visible = entries
                .filter((entry) => entry.isIntersecting)
                .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);

            if (visible.length) markCurrent(visible[0].target);
        }, {
            rootMargin: "-18% 0px -68% 0px",
            threshold: 0
        });

        for (const { target } of steps) observer.observe(target);
    }

    for (const { link, target } of steps) {
        link.addEventListener("click", () => markCurrent(target));
    }
})();
