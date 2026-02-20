// Основные JavaScript функции для веб-интерфейса

// ===== УТИЛИТЫ =====

function formatDate(dateString) {
    const date = new Date(dateString);
    return date.toLocaleString('ru-RU', {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    });
}

function showNotification(message, type = 'info') {
    const notification = document.createElement('div');
    notification.className = `alert alert-${type}`;
    notification.textContent = message;
    notification.style.position = 'fixed';
    notification.style.top = '20px';
    notification.style.right = '20px';
    notification.style.zIndex = '9999';
    notification.style.minWidth = '300px';
    
    document.body.appendChild(notification);
    
    setTimeout(() => {
        notification.remove();
    }, 5000);
}

function copyToClipboard(text) {
    navigator.clipboard.writeText(text).then(() => {
        showNotification('Скопировано в буфер обмена', 'success');
    }).catch(() => {
        showNotification('Ошибка копирования', 'danger');
    });
}

// ===== РАБОТА С API =====

async function apiRequest(endpoint, options = {}) {
    const defaultOptions = {
        headers: {
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        }
    };
    
    const fetchOptions = { ...defaultOptions, ...options };
    
    try {
        const response = await fetch(endpoint, fetchOptions);
        const data = await response.json();
        
        if (!response.ok) {
            throw new Error(data.error || 'Ошибка запроса');
        }
        
        return data;
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

// ===== ЗАГРУЗЧИК =====

function showLoader() {
    const loader = document.getElementById('loader');
    if (loader) {
        loader.classList.remove('hidden');
    }
}

function hideLoader() {
    const loader = document.getElementById('loader');
    if (loader) {
        loader.classList.add('hidden');
    }
}

// ===== БИЛЕТЫ =====

async function loadTicket(code, guestHash = null) {
    showLoader();
    
    try {
        let url = `/api/ticket/${code}?qr=1`;
        if (guestHash) {
            url += `&hash=${guestHash}`;
        }
        
        const data = await apiRequest(url);
        
        if (data.success) {
            displayTicket(data);
        } else {
            showError(data.error || 'Ошибка загрузки билета');
        }
    } catch (error) {
        showError(error.message);
    } finally {
        hideLoader();
    }
}

function displayTicket(data) {
    const ticket = document.getElementById('ticket');
    if (!ticket) return;
    
    ticket.classList.remove('hidden');
    
    // Заполнение данных
    document.getElementById('ticketCode').textContent = data.code;
    document.getElementById('ownerName').textContent = data.owner_name;
    document.getElementById('ownerEmail').textContent = data.owner_email;
    
    // Тип билета
    const typeElement = document.getElementById('ticketType');
    if (typeElement) {
        typeElement.textContent = data.ticket_type === 'vip' ? 'VIP' : 'Обычный';
    }
    
    // Статус
    const statusBadge = document.getElementById('statusBadge');
    if (statusBadge) {
        if (data.is_used) {
            statusBadge.textContent = '❌ ИСПОЛЬЗОВАН';
            statusBadge.className = 'status-badge status-used';
        } else if (data.is_expired) {
            statusBadge.textContent = '⚠️ ПРОСРОЧЕН';
            statusBadge.className = 'status-badge status-expired';
        } else {
            statusBadge.textContent = '✅ ДЕЙСТВИТЕЛЕН';
            statusBadge.className = 'status-badge status-valid';
        }
    }
    
    // Дата покупки
    const purchaseDate = document.getElementById('purchaseDate');
    if (purchaseDate && data.purchase_date) {
        purchaseDate.textContent = formatDate(data.purchase_date);
    }
    
    // Список гостей
    const guestsList = document.getElementById('guestsList');
    if (guestsList && data.guests) {
        guestsList.innerHTML = '';
        data.guests.forEach((guest, index) => {
            const li = document.createElement('li');
            li.className = 'guest-item';
            
            if (guest === data.guest_name) {
                li.innerHTML = `<strong>${guest}</strong> (текущий гость)`;
            } else {
                li.textContent = guest;
            }
            
            guestsList.appendChild(li);
        });
    }
    
    // QR код
    const qrImage = document.getElementById('qrImage');
    if (qrImage && data.qr_image) {
        qrImage.src = data.qr_image;
    }
}

function showError(message) {
    const ticket = document.getElementById('ticket');
    if (ticket) {
        ticket.classList.remove('hidden');
        ticket.innerHTML = `
            <div class="ticket-header">
                <h1>❌ Ошибка</h1>
            </div>
            <div class="ticket-body">
                <div class="alert alert-danger">
                    ${message}
                </div>
                <p class="text-center">Проверьте код билета или обратитесь к организаторам</p>
            </div>
        `;
    }
}

// ===== СТАТИСТИКА =====

async function loadDashboard() {
    showLoader();
    
    try {
        const data = await apiRequest('/api/stats');
        
        // Обновление статистики
        document.getElementById('totalOrders').textContent = data.orders?.total_orders || 0;
        document.getElementById('activeOrders').textContent = data.orders?.active_orders || 0;
        document.getElementById('closedOrders').textContent = data.orders?.closed_orders || 0;
        document.getElementById('revenue').textContent = data.orders?.revenue || 0;
        document.getElementById('totalScans').textContent = data.scans?.total_scans || 0;
        document.getElementById('successScans').textContent = data.scans?.success_scans || 0;
        
    } catch (error) {
        showNotification('Ошибка загрузки статистики', 'danger');
    } finally {
        hideLoader();
    }
}

// ===== ИНИЦИАЛИЗАЦИЯ =====

document.addEventListener('DOMContentLoaded', () => {
    // Проверка текущей страницы
    const path = window.location.pathname;
    
    if (path.startsWith('/ticket/')) {
        const code = path.split('/').pop();
        const params = new URLSearchParams(window.location.search);
        const hash = params.get('hash');
        loadTicket(code, hash);
    }
    
    if (path === '/dashboard') {
        loadDashboard();
    }
});