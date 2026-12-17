const species = ["setosa", "versicolor", "virginica"];
let graph;
async function refresh() {
  const status = document.getElementById("status");
  try {
    const recentUrl = document.querySelector('meta[name="iris-recent-url"]').content;
    const response = await fetch(recentUrl, {cache: "no-store", signal: AbortSignal.timeout(45000)});
    if (!response.ok) throw new Error(String(response.status));
    const data = await response.json();
    const counts = species.map(name => data.filter(row => row.prediction === name).length);
    const rows = document.getElementById("rows");
    rows.replaceChildren();
    for (const item of data) {
      const row = rows.insertRow();
      const values = [item.fileName, item.prediction, (item.confidence * 100).toFixed(1) + " %",
                      item.version, new Date(item.timestamp).toLocaleString("fr-FR")];
      for (const value of values) row.insertCell().textContent = value;
    }
    document.getElementById("summary").textContent = species.map((name,i) => name + " · " + counts[i]).join("     /     ");
    if (window.Chart) {
      if (!graph) graph = new Chart(document.getElementById("chart"), {type:"bar",
        data:{labels:species, datasets:[{label:"Fleurs",data:counts,backgroundColor:["#527a61","#a17150","#75628b"]}]},
        options:{indexAxis:"y",maintainAspectRatio:false,plugins:{legend:{display:false}},
                 scales:{x:{beginAtZero:true,ticks:{precision:0}}}}});
      else { graph.data.datasets[0].data = counts; graph.update(); }
    }
    status.textContent = (data.length ? "Mis à jour à " + new Date().toLocaleTimeString("fr-FR") : "En attente du premier fichier valide") + " · Actualisation toutes les 30 s";
  } catch (error) {
    status.textContent = "Actualisation impossible. Vérifiez la connexion à la fonction recent.";
  } finally { setTimeout(refresh, 30000); }
}
refresh();
