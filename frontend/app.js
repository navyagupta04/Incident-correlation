async function loadIncidents() {
  const target = document.getElementById("incidents");

  try {
    const response = await fetch("http://localhost:8000/incidents");
    if (!response.ok) {
      throw new Error(Request failed with status );
    }

    const data = await response.json();
    target.textContent = JSON.stringify(data, null, 2);
  } catch (error) {
    target.textContent = Failed to load incidents: ;
  }
}

loadIncidents();
