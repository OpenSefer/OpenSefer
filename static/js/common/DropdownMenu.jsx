import React, { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { InterfaceText } from '../Misc';
import Sefaria from '../sefaria/sefaria';
import Util from '../sefaria/util';

const DropdownMenuSeparator = () => {
  return <div className="dropdownSeparator"></div>;
};

const DropdownMenuItem = ({
  url,
  children,
  newTab,
  customCSS = null,
  preventClose = false,
  targetModule = null,
  analyticsEventName = null,
  analyticsEventText = null,
}) => {
  if (!newTab) {
    newTab = false;
  }

  const cssClasses = customCSS ? customCSS : 'interfaceLinks-option int-bi dropdownItem';
  const fullURL = targetModule ? Sefaria.util.fullURL(url, targetModule) : url;

  return (
    <a
      className={cssClasses}
      href={fullURL}
      target={newTab ? '_blank' : null}
      data-prevent-close={preventClose}
      data-anl-event={analyticsEventName}
      data-anl-text={analyticsEventText}
      onKeyDown={(e) => Util.handleKeyboardClick(e)}
      rel="noreferrer"
    >
      {children}
    </a>
  );
};

const NextRedirectAnchor = ({ url, children, className }) => {
  const onClick = (e) => {
    e.preventDefault();
    const currentPath = Sefaria.util.currentPath();
    window.location.href = `${url}?next=${encodeURIComponent(currentPath)}`;
  };
  return (
    <a
      className={className || 'interfaceLinks-option int-bi dropdownItem'}
      href="#"
      onClick={(e) => onClick(e)}
      onKeyDown={(e) => Util.handleKeyboardClick(e, onClick)}
    >
      {children}
    </a>
  );
};

const DropdownMenuItemLink = ({ url, children, newTab, preventClose = false }) => {
  if (!newTab) {
    newTab = false;
  }
  return (
    <a
      className={`interfaceLinks-option int-bi dropdownItem`}
      href={url}
      target={newTab ? '_blank' : null}
      data-prevent-close={preventClose}
      onKeyDown={(e) => Util.handleKeyboardClick(e)}
      rel="noreferrer"
    >
      {children}
    </a>
  );
};

const DropdownMenuItemWithCallback = ({ onClick, children, preventClose = false }) => {
  return (
    <div
      className={'interfaceLinks-option int-bi dropdownItem'}
      onClick={onClick}
      data-prevent-close={preventClose}
      role="button"
      tabIndex="0"
      onKeyDown={(e) => Util.handleKeyboardClick(e, onClick)}
    >
      {children}
    </div>
  );
};

const DropdownMenuItemWithIcon = ({ icon, textEn = '', descEn = '', descHe = '' }) => {
  return (
    <>
      <div className="dropdownHeader">
        <img src={icon} alt={Sefaria._('dropdown_menu.menu_icon')} />
        <span className="dropdownHeaderText">
          <InterfaceText>{textEn}</InterfaceText>
        </span>
      </div>
      {!!descEn && descEn.length > 0 && (
        <div className="dropdownDesc">
          <InterfaceText text={{ en: descEn, he: descHe }} />
        </div>
      )}
    </>
  );
};

/**
 * DropdownModuleItem - A dropdown menu item for module navigation with a colored dot indicator
 *
 * Used primarily in the module switcher to allow navigation between different Sefaria modules
 * (Library, Voices, Developers). Displays a colored dot and bilingual text.
 *
 * @param {string} url - The destination URL for the link
 * @param {boolean} newTab - Whether to open the link in a new tab
 * @param {string} [targetModule] - The target module identifier (e.g., Sefaria.LIBRARY_MODULE).
 *                                  If provided, the URL will be constructed using Sefaria.util.fullURL
 * @param {string} dotColor - CSS variable name for the colored dot (e.g., '--sefaria-blue', '--sheets-green')
 * @param {Object} text - Bilingual text object with 'en' and 'he' keys
 * @param {string} text.en - English text to display
 * @param {string} text.he - Hebrew text to display
 *
 * @example
 * <DropdownModuleItem
 *   url={"/"}
 *   newTab={false}
 *   targetModule={Sefaria.LIBRARY_MODULE}
 *   dotColor={'--sefaria-blue'}
 *   text={{ en: "Library", he: "ספריה" }}
 * />
 */
const DropdownModuleItem = ({ url, newTab, targetModule, dotColor, text }) => {
  const fullURL = targetModule ? Sefaria.util.fullURL(url, targetModule) : url;

  return (
    <a
      className="interfaceLinks-option int-bi dropdownItem dropdownModuleItem"
      href={fullURL}
      onKeyDown={(e) => Util.handleKeyboardClick(e)}
      target={newTab ? '_blank' : null}
      data-anl-event={'modswitch_item_click:click'}
      data-anl-text={text.en}
      rel="noreferrer"
    >
      <div className="dropdownHeader">
        <span className="dropdownDot" style={{ backgroundColor: `var(${dotColor})` }}></span>
        <span className="dropdownHeaderText">
          <InterfaceText text={text} />
        </span>
      </div>
    </a>
  );
};
DropdownModuleItem.propTypes = {
  url: PropTypes.string.isRequired,
  newTab: PropTypes.bool.isRequired,
  targetModule: PropTypes.string,
  dotColor: PropTypes.string.isRequired,
  text: PropTypes.shape({
    en: PropTypes.string.isRequired,
    he: PropTypes.string.isRequired,
  }).isRequired,
};

const DropdownMenu = ({
  children,
  buttonComponent,
  positioningClass,
  analyticsFeatureName = null,
  onOpen = null,
  onClose = null,
}) => {
  /**
   * DropdownMenu - A reusable dropdown menu component with keyboard navigation and analytics support
   *
   * @param {React.ReactNode} children - The content to display inside the dropdown menu
   * @param {React.ReactElement} buttonComponent - React component that triggers the dropdown (will be wrapped with click handler)
   * @param {string} positioningClass - CSS class for dropdown positioning. Options: 'headerDropdownMenu', 'readerDropdownMenu' (see s2.css)
   * @param {string} [analyticsFeatureName] - Optional feature name for analytics tracking (sets data-anl-feature_name)
   * @param {Function} [onOpen] - Optional callback fired when dropdown opens
   * @param {Function} [onClose] - Optional callback fired when dropdown closes. Receives event object: { type: 'passive' | 'active' }
   *
   * Behavior:
   * - Closes on: click outside, Escape key, Tab out, or clicking any item without data-prevent-close="true"
   * - Analytics: When analyticsFeatureName is provided, adds data-anl-* attributes for tracking open/close and item clicks
   * - Accessibility: Traps focus within dropdown when open, returns focus to button when closed
   * - Uses useState for isOpen to properly trigger re-renders for analytics data attributes
   */

  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef(null);
  const wrapperRef = useRef(null);
  const buttonRef = useRef(null);
  const isOpenRef = useRef(false);
  isOpenRef.current = isOpen;

  const handleButtonClick = (e) => {
    e.stopPropagation();
    setIsOpen((isOpen) => {
      const curState = !isOpen;
      if (curState) {
        onOpen?.();
      } else {
        onClose?.({ type: 'active' });
      }
      return curState;
    });
  };
  const handleContentsClick = (e) => {
    e.stopPropagation();

    const preventClose = e.target.closest('[data-prevent-close="true"]');
    // Only toggle if no preventClose element was found
    if (!preventClose) {
      setIsOpen(false);
      onClose?.({ type: 'active' });
    }
  };
  const handleHideDropdown = (event) => {
    if (event.key === 'Escape') {
      if (isOpenRef.current) {
        onClose?.({ type: 'passive' });
      } // document listener runs for closed menus too
      setIsOpen(false);
    }
  };
  const handleClickOutside = (event) => {
    if (wrapperRef.current && !wrapperRef.current.contains(event.target)) {
      if (isOpenRef.current) {
        onClose?.({ type: 'passive' });
      } // document listener runs for closed menus too
      setIsOpen(false);
    }
  };

  useEffect(() => {
    document.addEventListener('keydown', handleHideDropdown, true);
    document.addEventListener('click', handleClickOutside, true);
    return () => {
      document.removeEventListener('keydown', handleHideDropdown, true);
      document.removeEventListener('click', handleClickOutside, true);
    };
  }, []);

  useEffect(() => {
    if (isOpen && menuRef.current) {
      Util.focusFirstElement(menuRef.current);
    }
  }, [isOpen]);

  const handleMenuKeyDown = (e) => {
    Util.trapFocusWithTab(e, {
      container: menuRef.current,
      onClose: () => {
        setIsOpen(false);
        onClose?.(true); // Passive dismissal
      },
      returnFocusRef: buttonRef.current,
    });
  };

  return (
    <div className={positioningClass} ref={wrapperRef} data-anl-feature_name={analyticsFeatureName}>
      <div
        className="dropdownLinks-button"
        data-anl-event={analyticsFeatureName ? (isOpen ? 'modswitch_close:click' : 'modswitch_open:click') : null}
      >
        {/* 
                Using React.cloneElement to inject dropdown behavior into the button.
                We receive a pre-created React element (e.g., <DisplaySettingsButton/>) and need to add:
                - onClick: toggle the dropdown
                - ref: manage focus for keyboard navigation
                - tabIndex & onKeyDown: ensure keyboard accessibility (Space/Enter to activate)
                
                This approach allows parent components to pass any button element they want,
                while DropdownMenu handles the dropdown logic without the parent needing to know
                the implementation details.
              */}
        {React.cloneElement(buttonComponent, {
          onClick: handleButtonClick,
          ref: buttonRef,
          tabIndex: 0,
          onKeyDown: (e) => Util.handleKeyboardClick(e, handleButtonClick),
        })}
      </div>
      <div
        className={`dropdownLinks-menu ${isOpen ? 'open' : 'closed'}`}
        onClick={handleContentsClick}
        ref={menuRef}
        onKeyDown={handleMenuKeyDown}
      >
        {children}
      </div>
    </div>
  );
};

DropdownMenu.propTypes = {
  buttonComponent: PropTypes.element.isRequired,
};


// OpenSefer divergence (PNSFR-9, Phase 5; marker
// otzar-dropdownmenu-override-v1, formerly a webpack wrapper): a
// System / Light / Dark display-mode control under the language
// toggle. Contract shared with sites/otzar/middleware.py
// (pre-paint stamp) and static/otzar/load-otzar-css.js (mobile
// row): localStorage 'otzar-color-mode' in system|light|dark;
// dark/light stamp <html data-mode>, system stamps nothing;
// changes dispatch 'otzar:color-mode-change'. SSR renders
// "System" active; the saved choice is adopted after mount.
const OTZAR_MODE_STORAGE_KEY = 'otzar-color-mode';
const OTZAR_MODE_EVENT = 'otzar:color-mode-change';
const OTZAR_MODES = ['system', 'light', 'dark'];

function otzarReadMode() {
  try {
    const m = window.localStorage.getItem(OTZAR_MODE_STORAGE_KEY);
    return OTZAR_MODES.indexOf(m) >= 0 ? m : 'system';
  } catch (e) {
    return typeof document !== 'undefined' && document.documentElement.getAttribute('data-mode') || 'system';
  }
}

function otzarApplyMode(mode) {
  try {
    window.localStorage.setItem(OTZAR_MODE_STORAGE_KEY, mode);
  } catch (e) {
    /* storage unavailable: the stamp still applies this view */
  }
  const el = document.documentElement;
  if (mode === 'dark' || mode === 'light') {
    el.setAttribute('data-mode', mode);
  } else {
    el.removeAttribute('data-mode');
  }
  window.dispatchEvent(new CustomEvent(OTZAR_MODE_EVENT, { detail: mode }));
}

const DisplayModeToggle = () => {
  const [mode, setMode] = useState('system');
  useEffect(() => {
    setMode(otzarReadMode());
    const onEvent = (e) => setMode(e.detail || otzarReadMode());
    const onStorage = () => setMode(otzarReadMode());
    window.addEventListener(OTZAR_MODE_EVENT, onEvent);
    window.addEventListener('storage', onStorage);
    return () => {
      window.removeEventListener(OTZAR_MODE_EVENT, onEvent);
      window.removeEventListener('storage', onStorage);
    };
  }, []);
  const choose = (e, m) => {
    e.preventDefault();
    otzarApplyMode(m);
    setMode(m);
  };
  return (
    <>
      <div className="languageHeader otzarModeHeader">
        <InterfaceText>otzar.display_mode</InterfaceText>
      </div>
      <div
        className="dropdownLanguageToggle otzarModeToggle"
        role="group"
        aria-label={Sefaria._('otzar.display_mode')}
      >
        {OTZAR_MODES.map((m, i) => (
          <React.Fragment key={m}>
            {i > 0 && (
              <span className="otzarModeSeparator" aria-hidden="true">
                {'\u2022'}
              </span>
            )}
            <a
              href="#"
              data-prevent-close="true"
              className={'otzarModeOption' + (mode === m ? ' active' : '')}
              aria-pressed={mode === m}
              onClick={(e) => choose(e, m)}
              onKeyDown={(e) => Util.handleKeyboardClick(e, (ev) => choose(ev, m))}
            >
              {Sefaria._('otzar.display_mode_' + m)}
            </a>
          </React.Fragment>
        ))}
      </div>
    </>
  );
};
DisplayModeToggle.otzarOverride = 'otzar-dropdownmenu-override-v1';

const DropdownLanguageToggle = () => {
  return (
    <>
      <div className="languageHeader">
        <InterfaceText>dropdown_menu.site_language</InterfaceText>
      </div>
      <div className="dropdownLanguageToggle">
        <span className="englishLanguageButton">
          <NextRedirectAnchor
            className={`englishLanguageLink ${Sefaria.interfaceLang === 'english' ? 'active' : ''}`}
            url={'/interface/english'}
          >
            English
          </NextRedirectAnchor>
        </span>
        <NextRedirectAnchor
          className={`hebrewLanguageLink ${Sefaria.interfaceLang === 'hebrew' ? 'active' : ''}`}
          url={'/interface/hebrew'}
        >
          עברית
        </NextRedirectAnchor>
      </div>
      <DisplayModeToggle />
    </>
  );
};
export {
  DropdownMenu,
  DropdownMenuSeparator,
  DropdownMenuItemWithIcon,
  NextRedirectAnchor,
  DropdownMenuItemLink,
  DropdownMenuItem,
  DropdownMenuItemWithCallback,
  DropdownModuleItem,
  DropdownLanguageToggle,
};
