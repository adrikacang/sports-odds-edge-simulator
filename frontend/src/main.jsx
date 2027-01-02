import { Component } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './styles.css';

try {
  const theme = localStorage.getItem('theme'); // pilihan dari tombol mode
  if (theme) document.documentElement.dataset.theme = theme;
} catch { /* penyimpanan diblokir: ikut setelan sistem */ }

class Boundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <main>
        <div className="notice bad" role="alert">
          Terjadi kesalahan pada tampilan: {String(this.state.error.message || this.state.error)}. Muat ulang halaman.
        </div>
      </main>
    );
  }
}

createRoot(document.getElementById('root')).render(
  <Boundary>
    <App />
  </Boundary>,
);
