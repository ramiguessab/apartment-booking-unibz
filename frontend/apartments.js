import { api, clearMessages, escapeHtml, showError, showNotice } from "/common.js";

const apartmentsBody = document.getElementById("apartments-table-body");
const editApartmentPanel = document.getElementById("edit-apartment-panel");
const editApartmentHeading = document.getElementById("edit-apartment-heading");
const editApartmentForm = document.getElementById("edit-apartment-form");

let editingApartmentId = null;

function renderApartments(apartments, emptyMessage = "No apartments found.") {
  if (!apartments.length) {
    apartmentsBody.innerHTML = `<tr><td colspan="4" class="empty">${escapeHtml(emptyMessage)}</td></tr>`;
    return;
  }
  apartmentsBody.innerHTML = apartments
    .map(
      (apartment) => `
        <tr>
          <td>${apartment.id}</td>
          <td>${escapeHtml(apartment.name)}</td>
          <td>${escapeHtml(apartment.address)}</td>
          <td class="actions">
            <button type="button" data-action="edit-apartment" data-id="${apartment.id}">Edit</button>
            <button type="button" class="danger" data-action="delete-apartment" data-id="${apartment.id}">Remove</button>
          </td>
        </tr>`
    )
    .join("");
}

async function loadApartments(url = "/api/apartments", emptyMessage = "No apartments found.") {
  try {
    const apartments = await api(url);
    renderApartments(apartments, emptyMessage);
    return apartments;
  } catch (error) {
    showError(error.message);
    renderApartments([], "Unable to load apartments.");
    return [];
  }
}

function resetSearchUi() {
  document.getElementById("search-form").reset();
  document.getElementById("search-summary").hidden = true;
  document.getElementById("clear-search").hidden = true;
}

function hideEditApartment() {
  editingApartmentId = null;
  editApartmentPanel.hidden = true;
  editApartmentForm.reset();
}

document.getElementById("search-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessages();
  const from = document.getElementById("available_from").value;
  const to = document.getElementById("available_to").value;
  const summary = document.getElementById("search-summary");
  const clearButton = document.getElementById("clear-search");

  if ((from && !to) || (!from && to)) {
    showError("Provide both available_from and available_to to filter by availability.");
    return;
  }
  if (from && to) {
    const query = new URLSearchParams({ available_from: from, available_to: to });
    await loadApartments(
      `/api/apartments?${query.toString()}`,
      `No apartments available from ${from} to ${to}.`
    );
    summary.textContent = `Available from ${from} to ${to}`;
    summary.hidden = false;
    clearButton.hidden = false;
  } else {
    resetSearchUi();
    await loadApartments();
  }
});

document.getElementById("clear-search").addEventListener("click", async () => {
  clearMessages();
  resetSearchUi();
  await loadApartments();
});

document.getElementById("add-apartment-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessages();
  const form = event.currentTarget;
  try {
    const apartment = await api("/api/apartments", {
      method: "POST",
      body: {
        name: form.elements.name.value,
        address: form.elements.address.value,
      },
    });
    form.reset();
    resetSearchUi();
    showNotice(`Added apartment ${apartment.id}: ${apartment.name}.`);
    await loadApartments();
  } catch (error) {
    showError(error.message);
  }
});

apartmentsBody.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) {
    return;
  }
  const id = Number(button.dataset.id);
  clearMessages();

  if (button.dataset.action === "edit-apartment") {
    try {
      const apartment = await api(`/api/apartments/${id}`);
      editingApartmentId = id;
      editApartmentHeading.textContent = `Edit apartment ${id}`;
      editApartmentForm.elements.name.value = apartment.name;
      editApartmentForm.elements.address.value = apartment.address;
      editApartmentPanel.hidden = false;
      editApartmentPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      showError(error.message);
    }
    return;
  }

  if (button.dataset.action === "delete-apartment") {
    if (!window.confirm(`Remove apartment ${id}?`)) {
      return;
    }
    try {
      await api(`/api/apartments/${id}`, { method: "DELETE" });
      if (editingApartmentId === id) {
        hideEditApartment();
      }
      resetSearchUi();
      showNotice(`Removed apartment ${id}.`);
      await loadApartments();
    } catch (error) {
      showError(error.message);
    }
  }
});

editApartmentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (editingApartmentId === null) {
    return;
  }
  clearMessages();
  try {
    const apartment = await api(`/api/apartments/${editingApartmentId}`, {
      method: "PATCH",
      body: {
        name: editApartmentForm.elements.name.value,
        address: editApartmentForm.elements.address.value,
      },
    });
    showNotice(`Updated apartment ${apartment.id}: ${apartment.name}.`);
    hideEditApartment();
    resetSearchUi();
    await loadApartments();
  } catch (error) {
    showError(error.message);
  }
});

document.getElementById("cancel-edit-apartment").addEventListener("click", () => {
  clearMessages();
  hideEditApartment();
});

loadApartments();
