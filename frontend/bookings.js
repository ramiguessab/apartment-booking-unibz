import { api, clearMessages, escapeHtml, showError, showNotice } from "/common.js";

const bookingsBody = document.getElementById("bookings-table-body");
const editBookingPanel = document.getElementById("edit-booking-panel");
const editBookingHeading = document.getElementById("edit-booking-heading");
const editBookingHint = document.getElementById("edit-booking-hint");
const editBookingForm = document.getElementById("edit-booking-form");

let editingBookingId = null;

function renderBookings(bookings) {
  if (!bookings.length) {
    bookingsBody.innerHTML =
      '<tr><td colspan="6" class="empty">No bookings found.</td></tr>';
    return;
  }
  bookingsBody.innerHTML = bookings
    .map((booking) => {
      const actions =
        booking.status === "active"
          ? `<button type="button" data-action="edit-booking" data-id="${booking.id}">Edit dates</button>
             <button type="button" class="danger" data-action="cancel-booking" data-id="${booking.id}">Cancel</button>`
          : '<span class="muted">—</span>';
      return `
        <tr>
          <td>${booking.id}</td>
          <td>${booking.apartment_id} (${escapeHtml(booking.apartment_name)})</td>
          <td>${booking.start_date}</td>
          <td>${booking.end_date}</td>
          <td><span class="badge badge-${escapeHtml(booking.status)}">${escapeHtml(booking.status)}</span></td>
          <td class="actions">${actions}</td>
        </tr>`;
    })
    .join("");
}

async function loadApartmentOptions() {
  try {
    const apartments = await api("/api/apartments");
    const filterSelect = document.getElementById("filter-apartment");
    const bookingSelect = document.getElementById("booking-apartment");
    const filterValue = filterSelect.value;
    const bookingValue = bookingSelect.value;

    filterSelect.innerHTML =
      '<option value="">All apartments</option>' +
      apartments
        .map(
          (apartment) =>
            `<option value="${apartment.id}">${apartment.id} — ${escapeHtml(apartment.name)}</option>`
        )
        .join("");
    if ([...filterSelect.options].some((option) => option.value === filterValue)) {
      filterSelect.value = filterValue;
    }

    bookingSelect.innerHTML =
      '<option value="">Select an apartment</option>' +
      apartments
        .map(
          (apartment) =>
            `<option value="${apartment.id}">${apartment.id} — ${escapeHtml(apartment.name)} (${escapeHtml(apartment.address)})</option>`
        )
        .join("");
    if ([...bookingSelect.options].some((option) => option.value === bookingValue)) {
      bookingSelect.value = bookingValue;
    }

    document.getElementById("no-apartments-hint").hidden = apartments.length > 0;
  } catch (error) {
    showError(error.message);
  }
}

async function loadBookingsFromFilters() {
  const apartmentId = document.getElementById("filter-apartment").value;
  const status = document.getElementById("filter-status").value;
  const query = new URLSearchParams();
  if (apartmentId) {
    query.set("apartment_id", apartmentId);
  }
  if (status) {
    query.set("status", status);
  }
  const suffix = query.toString() ? `?${query.toString()}` : "";
  document.getElementById("clear-booking-filter").hidden =
    !apartmentId && status === "all";
  try {
    const bookings = await api(`/api/bookings${suffix}`);
    renderBookings(bookings);
    return bookings;
  } catch (error) {
    showError(error.message);
    renderBookings([]);
    return [];
  }
}

function hideEditBooking() {
  editingBookingId = null;
  editBookingPanel.hidden = true;
  editBookingForm.reset();
  editBookingHint.textContent = "";
}

document.getElementById("booking-filter-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessages();
  await loadBookingsFromFilters();
});

document.getElementById("clear-booking-filter").addEventListener("click", async () => {
  clearMessages();
  document.getElementById("booking-filter-form").reset();
  await loadBookingsFromFilters();
});

document.getElementById("create-booking-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  clearMessages();
  const form = event.currentTarget;
  const apartmentId = form.elements.apartment_id.value;
  if (!apartmentId) {
    showError("Select an apartment.");
    return;
  }
  try {
    const booking = await api("/api/bookings", {
      method: "POST",
      body: {
        apartment_id: Number(apartmentId),
        start_date: form.elements.start_date.value,
        end_date: form.elements.end_date.value,
      },
    });
    form.reset();
    showNotice(`Created booking ${booking.id}.`);
    await loadBookingsFromFilters();
  } catch (error) {
    showError(error.message);
  }
});

bookingsBody.addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-action]");
  if (!button) {
    return;
  }
  const id = Number(button.dataset.id);
  clearMessages();

  if (button.dataset.action === "edit-booking") {
    try {
      const booking = await api(`/api/bookings/${id}`);
      editingBookingId = id;
      editBookingHeading.textContent = `Edit booking ${id}`;
      editBookingHint.textContent = `Apartment ${booking.apartment_id} (${booking.apartment_name}) · status: ${booking.status}`;
      editBookingForm.elements.start_date.value = booking.start_date;
      editBookingForm.elements.end_date.value = booking.end_date;
      editBookingPanel.hidden = false;
      editBookingPanel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
      showError(error.message);
    }
    return;
  }

  if (button.dataset.action === "cancel-booking") {
    try {
      const booking = await api(`/api/bookings/${id}/cancel`, { method: "POST" });
      if (editingBookingId === id) {
        hideEditBooking();
      }
      showNotice(`Cancelled booking ${booking.id}.`);
      await loadBookingsFromFilters();
    } catch (error) {
      showError(error.message);
    }
  }
});

editBookingForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (editingBookingId === null) {
    return;
  }
  clearMessages();
  try {
    const booking = await api(`/api/bookings/${editingBookingId}`, {
      method: "PATCH",
      body: {
        start_date: editBookingForm.elements.start_date.value,
        end_date: editBookingForm.elements.end_date.value,
      },
    });
    showNotice(`Updated booking ${booking.id}.`);
    hideEditBooking();
    await loadBookingsFromFilters();
  } catch (error) {
    showError(error.message);
  }
});

document.getElementById("cancel-edit-booking").addEventListener("click", () => {
  clearMessages();
  hideEditBooking();
});

Promise.allSettled([loadApartmentOptions(), loadBookingsFromFilters()]);
