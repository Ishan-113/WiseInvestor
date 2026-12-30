const niftyForm = document.getElementById("nifty-observe");
const niftyStatus = document.getElementById("nifty-poll-status");

async function observeNifty() {
    try {
        const body = new FormData(niftyForm);
        body.set("action", "observe");
        const response = await fetch(niftyForm.getAttribute("action"), { method: "POST", body });
        if (response.status !== 204) {
            throw new Error("Paper scan unavailable");
        }
        window.location.reload();
    } catch {
        niftyStatus.textContent = "PAPER scan interrupted. Refresh to resume monitoring.";
    }
}

if (niftyForm) {
    window.setTimeout(observeNifty, 13000);
}
