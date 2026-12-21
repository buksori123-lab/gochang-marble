// 온라인 방(선생님·학생) 기능용 Firebase 설정
// Firebase 콘솔 > 프로젝트 설정 > 내 앱(웹 </>)에 나오는 firebaseConfig 값을 아래에 붙여 넣으세요.
// databaseURL(Realtime Database 주소)이 꼭 들어 있어야 해요.
// 이 값들은 웹에 공개되어도 괜찮은 값이에요. 대신 데이터베이스 보안 규칙을 README대로 설정해 주세요.
window.FIREBASE_CONFIG = {
  apiKey: "AIzaSyAea96m8ArE_sMcNkt8IJypo_fo92Obk8I",
  authDomain: "gochang-marble.firebaseapp.com",
  databaseURL: "https://gochang-marble-default-rtdb.asia-southeast1.firebasedatabase.app",
  projectId: "gochang-marble",
  storageBucket: "gochang-marble.firebasestorage.app",
  messagingSenderId: "942999730409",
  appId: "1:942999730409:web:7fb18d3e5f520d622c9878"
};
/* 예시
window.FIREBASE_CONFIG = {
  apiKey: "...",
  authDomain: "프로젝트ID.firebaseapp.com",
  databaseURL: "https://프로젝트ID-default-rtdb.asia-southeast1.firebasedatabase.app",
  projectId: "프로젝트ID",
  appId: "..."
};
*/
