(function () {
  function onReady(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
      return;
    }
    fn();
  }

  function toInt(value, fallbackValue) {
    var parsed = parseInt(value, 10);
    if (Number.isNaN(parsed)) {
      return fallbackValue;
    }
    return parsed;
  }

  function buildYearOptions(yearEl, minYear, maxYear, preferredYear) {
    yearEl.innerHTML = "";
    for (var year = maxYear; year >= minYear; year -= 1) {
      var option = document.createElement("option");
      option.value = String(year);
      option.textContent = String(year);
      yearEl.appendChild(option);
    }

    var finalYear = preferredYear;
    if (preferredYear > maxYear || preferredYear < minYear) {
      finalYear = maxYear;
    }
    yearEl.value = String(finalYear);
  }

  function buildQuarterOptions(periodEl, maxQuarter, preferredQuarter) {
    periodEl.innerHTML = "";
    for (var q = 1; q <= maxQuarter; q += 1) {
      var value = "Q" + String(q);
      var option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      periodEl.appendChild(option);
    }

    var finalQuarter = preferredQuarter;
    if (preferredQuarter < 1 || preferredQuarter > maxQuarter) {
      finalQuarter = 1;
    }
    periodEl.value = "Q" + String(finalQuarter);
  }

  onReady(function () {
    var yearEl = document.getElementById("id_year");
    var periodEl = document.getElementById("id_period");

    // Only quarterly record has period field in admin form.
    if (!yearEl || !periodEl) {
      return;
    }

    var now = new Date();
    var fallbackCurrentYear = now.getFullYear();
    var fallbackCurrentQuarter = Math.floor(now.getMonth() / 3) + 1;

    // Prefer server time injected from Django form attrs to avoid client clock mismatch.
    var currentYear = toInt(
      yearEl.getAttribute("data-server-current-year"),
      fallbackCurrentYear
    );
    var currentQuarter = toInt(
      yearEl.getAttribute("data-server-current-quarter"),
      fallbackCurrentQuarter
    );
    var minYear = 2000;

    function currentQuarterFromField() {
      var periodValue = periodEl.value || "Q1";
      return toInt(periodValue.replace("Q", ""), 1);
    }

    function syncByYearChange() {
      var selectedYear = toInt(yearEl.value, currentYear);
      var maxQuarter = selectedYear === currentYear ? currentQuarter : 4;
      var preferredQuarter = currentQuarterFromField();
      buildQuarterOptions(periodEl, maxQuarter, preferredQuarter);
    }

    function syncByQuarterChange() {
      var selectedQuarter = currentQuarterFromField();
      var maxYear = selectedQuarter > currentQuarter ? currentYear - 1 : currentYear;
      var preferredYear = toInt(yearEl.value, maxYear);

      buildYearOptions(yearEl, minYear, maxYear, preferredYear);

      // Re-apply quarter bound for the updated year.
      var selectedYear = toInt(yearEl.value, maxYear);
      var maxQuarter = selectedYear === currentYear ? currentQuarter : 4;
      buildQuarterOptions(periodEl, maxQuarter, selectedQuarter);
    }

    yearEl.addEventListener("change", syncByYearChange);
    periodEl.addEventListener("change", syncByQuarterChange);

    // Initial alignment when opening edit page.
    syncByYearChange();
    syncByQuarterChange();
  });
})();
