const express = require('express');
const path    = require('path');

const app  = express();
const PORT = 3001;

app.use(express.static(path.join(__dirname)));

app.get('*', (_req, res) => {
  res.sendFile(path.join(__dirname, 'index.html'));
});

app.listen(PORT, () => {
  console.log(`\n  ICRE React Dashboard`);
  console.log(`  ──────────────────────────────`);
  console.log(`  ➜  Local: http://localhost:${PORT}`);
  console.log(`  ➜  API:   http://localhost:8000\n`);
});
