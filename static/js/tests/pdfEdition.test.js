import React from 'react';
import ReactDOM from 'react-dom';
import { act } from 'react-dom/test-utils';
import { SidebarModules } from '../NavSidebar';
import Util from '../sefaria/util';

jest.mock('../sefaria/sefaria', () => ({
  interfaceLang: 'english',
  getVersions: async () => ({}),
  _: (key) => key,
}));
jest.mock('../Misc', () => ({
  InterfaceText: ({ text, children }) => text?.en || children,
  Dropdown: () => null,
}));
jest.mock('../NewsletterSignUpForm', () => ({}));
jest.mock('../Promotions', () => ({}));
jest.mock('../common/Button', () => ({}));

test('PDF links recover on navigation after failures and reuse a successful index', async () => {
  Util.setupPrototypes();
  const root = document.createElement('div');
  const originalFetch = global.fetch;
  global.fetch = jest
    .fn()
    .mockResolvedValueOnce({ ok: false, status: 503 })
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce({ ok: true, json: async () => ({ 'ahavas yisrael': { url: '/pdfs/book.pdf' } }) });

  async function navigate(sref) {
    await act(async () => {
      ReactDOM.render(<SidebarModules type="DownloadVersions" props={{ sref, showPdfEdition: true }} />, root);
    });
    return root.querySelector('.otzarPdfLink')?.getAttribute('href');
  }

  try {
    expect(await navigate('First')).toBeUndefined();
    expect(await navigate('Second')).toBeUndefined();
    expect(await navigate('Ahavas Yisrael')).toBe('/pdfs/book.pdf');
    expect(await navigate('No edition')).toBeUndefined();
    expect(await navigate('Ahavas Yisrael on Genesis')).toBe('/pdfs/book.pdf');
    expect(global.fetch).toHaveBeenCalledTimes(3);
    expect(global.fetch).toHaveBeenCalledWith('/pdfs/index.json');
  } finally {
    ReactDOM.unmountComponentAtNode(root);
    global.fetch = originalFetch;
  }
});
