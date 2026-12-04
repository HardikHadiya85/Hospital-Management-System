document.addEventListener("DOMContentLoaded", () => {
    const doctorSelect = document.getElementById("doctor_id");
    const dateInput = document.getElementById("appointment_date");
    const slotGrid = document.getElementById("slotGrid");
    const startTimeInput = document.getElementById("start_time");
    const slotMessage = document.getElementById("slotMessage");

    if (!doctorSelect || !dateInput || !slotGrid || !startTimeInput) {
        return;
    }

    async function loadSlots() {
        const doctorId = doctorSelect.value;
        const apptDate = dateInput.value;
        const preselected = startTimeInput.value;

        slotGrid.innerHTML = "";
        if (!doctorId || !apptDate) {
            slotMessage.textContent = "Select a doctor and appointment date to view available slots.";
            return;
        }

        slotMessage.textContent = "Loading available time slots...";
        try {
            const url = `/appointments/api/slots?doctor_id=${encodeURIComponent(doctorId)}&date=${encodeURIComponent(apptDate)}`;
            const resp = await fetch(url);
            const data = await resp.json();
            if (!resp.ok || !data.ok) {
                slotMessage.textContent = data.error || "Unable to load slots.";
                return;
            }

            const slots = data.slots || [];
            if (slots.length === 0) {
                startTimeInput.value = "";
                slotMessage.textContent = "No clinic hours scheduled for this doctor on the selected date.";
                return;
            }

            const availableCount = slots.filter((s) => s.available).length;
            slotMessage.textContent =
                availableCount > 0
                    ? `${availableCount} slot(s) available. Click a slot below:`
                    : "All slots for this date are booked or have passed.";

            slots.forEach((slot) => {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "slot-btn";
                btn.textContent = `${slot.start} - ${slot.end}`;

                if (!slot.available) {
                    btn.disabled = true;
                    btn.classList.add(`slot-${slot.state}`);
                    btn.title = slot.state === "booked" ? "Already booked" : "Past time";
                } else {
                    if (preselected === slot.start) {
                        btn.classList.add("selected");
                    }
                    btn.addEventListener("click", () => {
                        slotGrid.querySelectorAll(".slot-btn.selected").forEach((el) => {
                            el.classList.remove("selected");
                        });
                        btn.classList.add("selected");
                        startTimeInput.value = slot.start;
                    });
                }
                slotGrid.appendChild(btn);
            });
        } catch (_err) {
            slotMessage.textContent = "Network error while checking doctor availability.";
        }
    }

    doctorSelect.addEventListener("change", () => {
        startTimeInput.value = "";
        loadSlots();
    });
    dateInput.addEventListener("change", () => {
        startTimeInput.value = "";
        loadSlots();
    });

    if (doctorSelect.value && dateInput.value) {
        loadSlots();
    }
});
