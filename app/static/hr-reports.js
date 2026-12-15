const attendanceBadges = [...document.querySelectorAll('[data-hr-status-url]')];

async function loadAttendanceBadges() {
  while (attendanceBadges.length) {
    const badge = attendanceBadges.shift();
    try {
      const response = await fetch(badge.dataset.hrStatusUrl, {cache: 'no-store'});
      if (!response.ok) throw new Error('Attendance lookup failed');
      const status = await response.json();
      badge.textContent = status.label;
      badge.dataset.tone = status.tone;
    } catch {
      badge.textContent = 'Attendance unavailable';
    }
  }
}

for (let worker = 0; worker < 3; worker++) loadAttendanceBadges();
